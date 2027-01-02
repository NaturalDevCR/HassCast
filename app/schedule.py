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


def calendar(value):
    try:
        day = date.fromisoformat(value)
        if day.year < 1970 or day.year > 9998:
            raise ValueError
    except ValueError:
        raise ValueError("Select a valid date.") from None
    return day.isoformat()


def validate(d, cfg):
    i = d.get("id")
    if i and i not in cfg["rules"]:
        raise ValueError("The schedule no longer exists.")
    targets = d["targets"]
    if (
        not isinstance(targets, list)
        or not targets
        or any(e not in cfg["screens"] for e in targets)
    ):
        raise ValueError("Choose at least one configured screen.")
    if d["playlist"] not in cfg["lists"]:
        raise ValueError("Choose a playlist for the schedule.")
    priority = d["priority"]
    if type(priority) is not int or not 0 <= priority <= 100:
        raise ValueError("The priority must be between 0 and 100.")
    kind = d["kind"]
    if kind not in ("weekly", "date", "default"):
        raise ValueError("Wrong schedule type.")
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
            raise ValueError("Use 24-hour times.")
        rule[field] = d[field]
    if rule["start"] == rule["end"]:
        raise ValueError("The end must differ from the start.")
    if kind == "weekly":
        days = d["days"]
        if (
            not isinstance(days, list)
            or not days
            or any(type(n) is not int or not 0 <= n <= 6 for n in days)
        ):
            raise ValueError("Choose at least one weekday.")
        rule["days"] = sorted(set(days))
        for field in ("since", "until"):
            if d.get(field):
                rule[field] = calendar(d[field])
        if rule.get("since", "") > rule.get("until", "9999"):
            raise ValueError("The last day must not be before the first one.")
    else:
        rule["date"] = calendar(d["date"])
    return rule


def starts(rule, day):
    """Whether a rule begins on this day. An overnight one ends on the next."""
    iso = day.isoformat()
    if rule["kind"] == "date":
        return iso == rule["date"]
    return day.weekday() in rule["days"] and rule.get("since", "") <= iso <= rule.get(
        "until", "9999"
    )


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
                if not starts(r, day):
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
