"""
calendar_export.py

Turns deadlines into an .ics file that calendar apps can import.
"""

from datetime import date, datetime, timedelta, timezone

from icalendar import Alarm, Calendar, Event

# Days of warning. Notice periods and renewals need time to act on.
REMINDER_DAYS = {"notice": (14, 3), "renewal": (14, 3), "payment": (3,)}
DEFAULT_REMINDER_DAYS = (7, 1)


def _repeat_rule(deadline: dict, day: date) -> dict:
    if deadline["repeats"] == "weekly":
        rule = {"FREQ": "WEEKLY"}
    elif deadline["repeats"] == "yearly":
        rule = {"FREQ": "YEARLY"}
    else:
        rule = {"FREQ": "MONTHLY"}
        if deadline["repeats"] == "quarterly":
            rule["INTERVAL"] = 3
        if day.day > 28:
            # Otherwise calendars skip months that don't have this day. This
            # picks the last of these days that the month does have.
            rule["BYMONTHDAY"] = list(range(28, day.day + 1))
            rule["BYSETPOS"] = -1
    if deadline["repeat_until"]:
        rule["UNTIL"] = date.fromisoformat(deadline["repeat_until"])
    return rule


def _description(deadline: dict, filename: str) -> str:
    source = filename if deadline["page"] is None else f"{filename}, page {deadline['page']}"
    lines = [deadline["action"], f"\"{deadline['quote']}\"\n{source}" if deadline["quote"] else source]
    if deadline["calculation"]:
        lines.append(f"Worked out as: {deadline['calculation']}.")
    if deadline["checks"]:
        lines.append("Please check: " + " ".join(deadline["checks"]))
    lines.append("Found by AI. Confirm it against the document.")
    return "\n\n".join(line for line in lines if line)


def build_calendar(deadlines: list[dict], filename: str) -> bytes:
    """Build an .ics file with one all-day event for each dated deadline."""
    cal = Calendar()
    cal.add("prodid", "-//Dossier//Deadlines//EN")
    cal.add("version", "2.0")
    cal.add("method", "PUBLISH")

    for deadline in deadlines:
        if not deadline["date"]:
            continue
        day = date.fromisoformat(deadline["date"])
        event = Event()
        # The same deadline keeps its UID, so importing twice doesn't duplicate it.
        event.add("uid", f"{deadline['id']}@dossier")
        event.add("dtstamp", datetime.now(timezone.utc))
        event.add("summary", deadline["title"])
        event.add("description", _description(deadline, filename))
        event.add("dtstart", day)
        event.add("dtend", day + timedelta(days=1))
        event.add("transp", "TRANSPARENT")  # Don't show the day as busy
        if deadline["repeats"]:
            event.add("rrule", _repeat_rule(deadline, day))
        for days in REMINDER_DAYS.get(deadline["category"], DEFAULT_REMINDER_DAYS):
            alarm = Alarm()
            alarm.add("action", "DISPLAY")
            alarm.add("description", deadline["title"])
            # All-day events start at midnight, so this is 9 AM that many days before.
            alarm.add("trigger", timedelta(hours=9) - timedelta(days=days))
            event.add_component(alarm)
        cal.add_component(event)
    return cal.to_ical()
