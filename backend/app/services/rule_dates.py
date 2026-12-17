"""Inclusive India-local calendar periods for assistant queries."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

DAY = timedelta(days=1)
NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13)))
MONTHS = {name.lower(): i for names in (calendar.month_name, calendar.month_abbr)
          for i, name in enumerate(names) if i}
MONTHS["sept"] = 9
DATE = r"\d{4}-\d{2}-\d{2}"
PERIOD = re.compile(
    rf"\b(?:{DATE}|today|yesterday|(?:this|current|last|previous) (?:week|month|year)"
    rf"|(?:past|last) (?:\d+|{'|'.join(NUMBERS)}) (?:days|months)"
    rf"|(?:{'|'.join(MONTHS)})(?: \d{{4}})?)\b"
)


class Clarify(ValueError):
    pass


def shift(month: date, n: int) -> date:
    year, index = divmod(month.year * 12 + month.month - 1 + n, 12)
    return date(year, index + 1, 1)


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    partial: bool = False

    @property
    def label(self):
        span = str(self.start) if self.start == self.end else f"{self.start} to {self.end}"
        return span + (" (in progress)" if self.partial else "")

    @property
    def days(self):
        return (self.end - self.start).days + 1


def period(token: str, today: date) -> Period:
    first = today.replace(day=1)
    if token in ("today", "yesterday") or re.fullmatch(DATE, token):
        day = {"today": today, "yesterday": today - DAY}.get(token)
        start = end = day or date.fromisoformat(token)
    elif token.endswith(("days", "months")):
        _, count, unit = token.split()
        n = int(NUMBERS.get(count, count))
        if not 1 <= n <= (366 if unit == "days" else 12):
            raise Clarify("Try 1–366 days or 1–12 months.")
        if unit == "days":
            start, end = today - DAY * (n - 1), today
        else:
            start, end = shift(first, -n), first - DAY
    elif token.split()[0] in MONTHS:
        name, *year = token.split()
        month = MONTHS[name]
        start = date(int(year[0]) if year else today.year - (month > today.month), month, 1)
        end = shift(start, 1) - DAY
    else:
        prefix, unit = token.split()
        back = int(prefix in ("last", "previous"))
        if unit == "week":
            start = today - DAY * (today.weekday() + 7 * back)
            end = start + DAY * 6
        elif unit == "year":
            start = date(today.year - back, 1, 1)
            end = start.replace(month=12, day=31)
        else:
            start = shift(first, -back)
            end = shift(start, 1) - DAY
    if start > today:
        raise Clarify("Please choose a period that has already started.")
    return Period(start, min(end, today), end > today or end == today)


def dates(text, today):
    tokens = PERIOD.findall(text)
    rest = PERIOD.sub(" ", text)
    if re.search(r"\b(?:quarter|fortnight|tomorrow|next (?:month|week|year)|months? ago|days? ago|(?:in|during|for) \d{4})\b|\d+/\d+", rest):
        raise Clarify("Please specify a period, for example March 2025 or two YYYY-MM-DD dates.")
    if re.search(r"\d{1,4}-\d{1,2}-\d+|\b(?:past|last) \w+ (?:days|months|weeks|years)\b", rest):
        raise Clarify("Try a YYYY-MM-DD date or a supported period such as last 30 days.")
    try:
        spans = [period(t, today) for t in tokens]
    except (ValueError, OverflowError) as error:
        raise Clarify("Please check the dates. Try a past month or YYYY-MM-DD.") from error
    if len(spans) == 2 and all(re.fullmatch(DATE, t) for t in tokens) and not re.search(r"compare|versus|\bvs\b", text):
        if spans[0].start > spans[1].end:
            raise Clarify("Please put the earlier date first.")
        return [Period(spans[0].start, spans[1].end)]
    if len(spans) > 2:
        raise Clarify("Please choose at most two periods.")
    return spans
