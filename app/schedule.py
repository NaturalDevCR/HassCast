"""Resolve local calendar rules into absolute, start-inclusive playback windows."""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from library import label, uid


@dataclass(frozen=True)
class Window:
    rule: str
    playlist: str
    start: float
    end: float
    priority: int

    @property
    def key(self):
        return (self.rule, self.playlist, self.start)


def validate(d, cfg):
    i = d.get("id")
    if i and i not in cfg["rules"]:
        raise ValueError("El horario ya no existe.")
    targets = d["targets"]
    if (
        not isinstance(targets, list)
        or not targets
        or any(e not in cfg["screens"] for e in targets)
    ):
        raise ValueError("Elige al menos una pantalla configurada.")
    if d["playlist"] not in cfg["lists"]:
        raise ValueError("Elige una playlist.")
    priority = d["priority"]
    if type(priority) is not int or not 0 <= priority <= 100:
        raise ValueError("La prioridad debe estar entre 0 y 100.")
    kind = d["kind"]
    if kind not in ("weekly", "date", "default"):
        raise ValueError("Tipo de horario incorrecto.")
    rule = {
        "id": i or uid(),
        "name": label(d["name"]),
        "kind": kind,
        "targets": list(dict.fromkeys(targets)),
        "playlist": d["playlist"],
        "priority": priority,
        "enabled": d.get("enabled") is True,
    }
    if kind == "default":
        return rule
    for field in ("start", "end"):
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", d[field]):
            raise ValueError("Usa horas en formato de 24 horas.")
        rule[field] = d[field]
    if rule["start"] == rule["end"]:
        raise ValueError("La hora de fin debe ser distinta del inicio.")
    if kind == "weekly":
        days = d["days"]
        if (
            not isinstance(days, list)
            or not days
            or any(type(n) is not int or not 0 <= n <= 6 for n in days)
        ):
            raise ValueError("Elige al menos un día de la semana.")
        rule["days"] = sorted(set(days))
    else:
        try:
            day = date.fromisoformat(d["date"])
            if day.year < 1970 or day.year > 9998:
                raise ValueError
        except ValueError:
            raise ValueError("Selecciona una fecha válida.") from None
        rule["date"] = day.isoformat()
    return rule


def resolve(rules, zone: ZoneInfo, wall: float):
    today = datetime.fromtimestamp(wall, zone).date()
    winners = {}
    for r in rules.values():
        if not r["enabled"]:
            continue
        if r["kind"] == "default":
            # A constant anchor keeps fallback loops in phase across interruptions.
            start, end = 0, float("inf")
            priority = r["priority"] - 101
        else:
            begin = time.fromisoformat(r["start"])
            finish = time.fromisoformat(r["end"])
            overnight = finish < begin
            start = end = 0
            for day in (today, today - timedelta(days=1)):
                if r["kind"] == "weekly" and day.weekday() not in r["days"]:
                    continue
                if r["kind"] == "date" and day.isoformat() != r["date"]:
                    continue
                start = datetime.combine(day, begin, zone).timestamp()
                end = datetime.combine(
                    day + timedelta(days=int(overnight)), finish, zone
                ).timestamp()
                if start <= wall < end:
                    break
            else:
                continue
            priority = r["priority"]
        candidate = Window(r["id"], r["playlist"], start, end, priority)
        for e in r["targets"]:
            old = winners.get(e)
            if not old or (priority, start) >= (old.priority, old.start):
                winners[e] = candidate
    return winners
