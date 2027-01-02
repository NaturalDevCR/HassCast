"""A bounded local log. Playback evidence updates one row per transmission."""

import sqlite3

LIMIT = 20000
ACTIONS = {
    "play": "Start presentation",
    "image": "Show temporary content",
    "media": "Show sent content",
    "pause": "Pause",
    "stop": "Stop",
    "next": "Next item",
    "previous": "Previous item",
    "sync": "Synchronize",
    "resume": "Resume",
    "restart": "Restart presentation",
    "auto": "Return to schedule",
    "countdown": "Start countdown",
    "return": "End countdown",
    "suspend": "Suspend schedule",
    "select": "Assign playlist",
}


class History:
    def __init__(self, db):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, screen TEXT,
              name TEXT, kind TEXT, detail TEXT, playlist TEXT, image TEXT,
              requested REAL, confirmed REAL);
            CREATE INDEX IF NOT EXISTS events_screen ON events(screen,id);
            CREATE INDEX IF NOT EXISTS events_kind ON events(kind,id);
        """)
        self.version = db.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[
            0
        ]
        self.last = {}

    def record(self, at, screen, name, kind, detail, playlist="", image=""):
        with self.db:
            num = self.db.execute(
                """INSERT INTO events(at,screen,name,kind,detail,playlist,image)
              VALUES(?,?,?,?,?,?,?)""",
                (at, screen, name, kind, detail, playlist, image),
            ).lastrowid
            if num > LIMIT:
                self.db.execute("DELETE FROM events WHERE id<=?", (num - LIMIT,))
        self.version += 1
        if kind == "error":
            self.last.pop(screen, None)
        if num > LIMIT:
            evicted = num - LIMIT
            for key, value in list(self.last.items()):
                if value and value[0] == evicted:
                    self.last.pop(key)
        return num

    def mark(self, num, at, confirmed=False):
        if not num:
            return
        col = "confirmed" if confirmed else "requested"
        with self.db:
            change = self.db.execute(
                f"UPDATE events SET {col}=? WHERE id=? AND {col} IS NULL", (at, num)
            )
            self.version += change.rowcount

    def rename(self, old, new):
        """A television takes the place of another, with its past."""
        with self.db:
            self.db.execute("UPDATE events SET screen=? WHERE screen=?", (new, old))
        self.last.pop(old, None)
        self.last.pop(new, None)
        self.version += 1

    def last_error(self, e):
        if e not in self.last:
            row = self.db.execute(
                "SELECT id,at,detail FROM events WHERE screen=? AND kind='error' ORDER BY id DESC LIMIT 1",
                (e,),
            ).fetchone()
            self.last[e] = row
        row = self.last[e]
        return {"at": row[1], "detail": row[2]} if row else None

    def query(self, screen="", kind="", before=0):
        conditions = []
        values = []
        for key, val in [("screen", screen), ("kind", kind)]:
            if val:
                conditions.append(key + "=?")
                values.append(val)
        if int(before):
            conditions.append("id<?")
            values.append(int(before))
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        cursor = self.db.cursor()
        cursor.row_factory = sqlite3.Row
        rows = [
            dict(row)
            for row in cursor.execute(
                "SELECT * FROM events" + where + " ORDER BY id DESC LIMIT 51", values
            )
        ]
        return {"events": rows[:50], "more": len(rows) > 50}


def synchronization(sessions, status, devices, now):
    """Compare intended loop phases, not clocks or pixels on physical displays."""
    grouped = {}
    for e, s in status.items():
        s.update(sync="stopped", offset_ms=None, reference=None, peers=0)
        if s["mode"] == "stopped":
            continue
        if s["countdown"]:
            s["sync"] = "live"
            continue
        if not s["playlist"]:
            s["sync"] = "temporary"
            continue
        grouped.setdefault(s["playlist"], []).append(e)
    for members in grouped.values():
        ref = min(members)
        first = sessions[ref]
        if any(
            status[e]["error"]
            or devices.get(e, {}).get("state") in ("unavailable", "unknown", None)
            for e in members
        ):
            sync = "waiting"
        elif len(members) == 1:
            sync = "solo"
        elif any(
            sessions[e].order != first.order or sessions[e].lengths != first.lengths
            for e in members
        ):
            sync = "order"
        elif any(
            (sessions[e].paused is None) != (first.paused is None) for e in members
        ):
            sync = "paused"
        else:
            period = sum(first.lengths)

            def phase(t):
                return ((now if t.paused is None else t.paused) - t.epoch) % period

            origin = phase(first)
            sync = (
                "confirmed"
                if all(
                    status[e]["confirmed"]
                    and status[e]["image"] == status[ref]["image"]
                    for e in members
                )
                else "aligned"
            )
            for e in members:
                delta = (phase(sessions[e]) - origin + period / 2) % period - period / 2
                status[e].update(reference=ref, offset_ms=round(delta * 1000))
                if abs(delta) > 0.25:
                    sync = "offset"
        for e in members:
            status[e].update(peers=len(members) - 1, sync=sync)
