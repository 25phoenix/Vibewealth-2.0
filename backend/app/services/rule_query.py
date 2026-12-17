"""Ordered matching of questions. Only names supplied by the owner's catalog are eligible."""

import re
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.services.rule_dates import Clarify, NUMBERS, PERIOD, Period, dates, period

HELP = ("I’m a read-only, rule-based assistant. Ask about balances, income, spending, budgets, "
        "goals or transactions. Try “Compare spending with last month” or “Can I afford ₹5k?”")
UNSUPPORTED = "I can’t perform that request. " + HELP
EXPENSE = r"spend(?:ing|s)?|spent|expenses?|expenditures?|paid|pay|outgoings?|outflows?"
INCOME = r"income|earn(?:ings?|ed)?|receive[d]?|inflows?"
SAVING = r"sav(?:e|ed|ings?)|cash flow|surplus|net income"
RANK = r"biggest|largest|highest|most|top|smallest|lowest|least"
COMPARE = r"compare|compared|versus|vs|more than|less than|increasing|decreasing|trend|more or less|difference"
LOOKUP = r"transactions?|payments?|recent|latest|above|below|under|greater than|list|show expenses|show income"
SIMULATION = r"what if|suppose|reduce|cut|less monthly|less per month|save annually|increases? by|decreases? by"
MONEY = re.compile(r"(?<![\w.,])(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|k|thousand|%|percent(?:age)?)?(?!\w)")
UUID_TEXT = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)


@dataclass(frozen=True)
class Entity:
    kind: str
    id: UUID
    name: str
    flow: str = ""


@dataclass
class Query:
    intent: str
    text: str
    spans: list[Period]
    account: Entity | None = None
    category: Entity | None = None
    goal: Entity | None = None
    amount: int | None = None
    percent: Decimal | None = None
    limit: int = 5
    flow: str | None = None


def normalize(text):
    text = re.sub(r"[^a-z0-9₹%.,\-\s\u0080-\uffff]", " ", text.casefold())
    text = re.sub(r"(?<!\d)[.,]|[.,](?!\d)", " ", text)
    return " ".join(text.split()).replace("expences", "expenses").replace("spendings", "spending")


def has(text, pattern):
    return bool(re.search(rf"\b(?:{pattern})\b", text))


def quantity(text):
    matches = MONEY.findall(PERIOD.sub(" ", text))
    if len(matches) != 1 or re.search(r"-\s*(?:₹|rs|inr)?\s*\d", PERIOD.sub("", text)):
        raise Clarify("Please give one positive amount or percentage.")
    raw, unit = matches[0]
    if len(raw) > 21 or not re.fullmatch(
        r"(?:\d{1,14}|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?", raw
    ):
        raise Clarify("Please check the number and use at most two decimal places.")
    value = Decimal(raw.replace(",", ""))
    if not value:
        raise Clarify("Please use a positive number.")
    if unit.startswith(("%", "percent")):
        return None, value
    multiplier = 100000 if unit.startswith("la") else 1000 if unit else 1
    return int(value * multiplier * 100), None


def match_entity(text, catalog, kind, flow=None):
    """A full name wins over overlapping aliases, never over a second named filter."""
    matches = []
    ignored = {"and", "the", "for", "account", "goal", "money", "my", "new"}
    if kind != "account" or not has(text, "account|balance"):
        ignored.add("savings")
    for item in catalog:
        if item.kind != kind or (flow and item.flow != flow):
            continue
        name = normalize(item.name)
        if not name:
            continue
        words = {w for w in name.split() if len(w) >= 3 and w not in ignored}
        if has(text, re.escape(name)):
            matches.append((item, name, True))
        else:
            for word in sorted(words):
                if has(text, re.escape(word)):
                    matches.append((item, word, False))
                    break
    full = [name for _, name, exact in matches if exact]
    best = [item for item, alias, exact in matches
            if exact or not any(alias in name.split() for name in full)]
    if len(best) > 1:
        raise Clarify(f"Which {kind} do you mean? Please use one full name.")
    return best[0] if best else None


FILTER = r"above|below|under|greater than|more than|over|less than"
COMMAND = (r"delete|remove|create|insert|update|edit|add|transfer|send|record|log|drop|ignore|"
           r"invest|sql|password|execute|change|reset|withdraw|cancel|rename|another user|other users")


def classify(t, goal):
    spend, income = has(t, EXPENSE), has(t, INCOME)
    balance = has(t, r"balances?|how much money|how much cash|how much do i have|how much is in|accounts?|funds")
    threshold = re.search(rf"\b(?:{FILTER})\s*(?:₹|rs\.?|inr)?\s*\d", PERIOD.sub("", t))
    rules = [
        ("help", has(t, r"what can you do|what questions|help") or t in {"hi", "hello", "hey", "hello there"}),
        ("purchase", has(t, r"afford|purchase|buy|balance .*if|if i spent|if i spend")),
        ("simulate", has(t, SIMULATION) or (not goal and has(t, "save .*every month|save .*monthly"))),
        ("budget", has(t, r"budgets?")),
        ("goal", goal or has(t, r"goals?|deadline|contribute|saved for|save for|how much more do i need")),
        ("balance", has(t, "available to spend") or
         (balance and not (spend or income or has(t, r"transactions?|payments?")))),
        ("breakdown", has(t, r"breakdown|categor(?:y|ies)|where .*money|where .*spend|percentage|share|proportion")),
        ("transactions", has(t, LOOKUP) or threshold or (has(t, RANK) and (spend or income))),
        ("savings", (spend and income) or has(t, r"net income|cash flow|surplus")),
        ("income", income),
        ("expense", spend),
        ("savings", has(t, SAVING)),
    ]
    return next((name for name, matched in rules if matched), None)


def resolve_goal(t, catalog, goal, previous, follow):
    if goal or has(t, "goals"):
        return goal
    if previous and previous.intent == "goal" and follow and " for " not in t:
        goal = previous.goal
    available = [e for e in catalog if e.kind == "goal"]
    if not goal and available:
        if len(available) > 1 or " for " in t:
            raise Clarify("Which savings goal do you mean? Please include its name.")
        goal = available[0]
    return goal


def reporting_periods(q, today):
    spans = q.spans
    if q.intent in {"balance", "goal", "purchase"}:
        if spans and spans != [period("today", today)]:
            raise Clarify("I can show current balances and allocations. Ask about spending for historical periods.")
        return spans
    compare = has(q.text, COMPARE) and not has(q.text, r"last .*months|past .*months")
    if q.intent in {"income", "expense", "savings"} and (compare or len(spans) == 2):
        if len(spans) < 2:
            current, prior = period("this month", today), period("last month", today)
            if spans and spans[0] not in (current, prior):
                raise Clarify("Which two periods would you like to compare?")
            spans = [prior, current]
        return sorted(spans, key=lambda s: s.start)
    if len(spans) > 1:
        raise Clarify("Please choose a single period for this question.")
    if not spans and q.intent != "transactions":
        return [period("this month", today)]
    return spans


def transaction_filters(q):
    t = PERIOD.sub("", q.text)
    if has(t, FILTER) and not (t.rstrip().endswith("over") and q.spans):
        q.amount, percent = quantity(t)
        if percent:
            raise Clarify("Please specify a filter amount in rupees.")
    count = re.search(rf"\b(\d+|{'|'.join(NUMBERS)}) (?:\w+ ){{0,2}}"
                      r"(?:transactions?|expenses?|payments?|biggest|largest|smallest)\b", t)
    q.limit = int(NUMBERS.get(count[1], count[1])) if count else 1 if has(t, RANK) else 5
    if not 1 <= q.limit <= 15:
        raise Clarify("Please request 1 to 15 transactions at a time.")


def parse(text, today, catalog=(), previous=None):
    t = normalize(text)
    if not t or has(t, COMMAND) or re.match(r"(?:please )?pay\b", t):
        return Query("unsupported", t, [])
    follow = has(t, r"what about|how about") or t.startswith(("and ", "how much more", "when will", "how much should"))
    goal = match_entity(t, catalog, "goal") if has(t, r"goals?|for|deadline|reach|contribute") else None
    intent = classify(t, goal)
    if intent == "help":
        return Query(intent, t, [])
    spans = dates(t, today)
    if not intent and (follow or spans):
        if not previous or previous.intent not in {
            "income", "expense", "savings", "transactions", "budget", "goal", "balance", "breakdown"
        }:
            raise Clarify("What would you like to check — spending, income, goals or balances?")
        intent, follow = previous.intent, True
    if not intent:
        return Query("unsupported", t, [])
    q = Query(intent, t, spans)
    if intent == "goal":
        q.goal = resolve_goal(t, catalog, goal, previous, follow)
    if intent in {"expense", "budget", "breakdown", "income"}:
        q.flow = "income" if intent == "income" else "expense"
    elif intent in {"transactions", "simulate"}:
        q.flow = "income" if has(t, INCOME) else "expense" if has(t, EXPENSE) else None
    if intent in {"expense", "income", "budget", "breakdown", "transactions", "simulate"}:
        q.category = match_entity(t, catalog, "category", q.flow)
    if intent in {"expense", "income", "balance", "purchase", "transactions", "breakdown"}:
        q.account = match_entity(t, catalog, "account")
    if follow and previous and previous.intent == intent:
        q.category = q.category or previous.category
        q.account = q.account or previous.account
        q.flow = q.flow or previous.flow
        q.spans = spans or previous.spans[-1:]
        if intent == "transactions" and not has(t, LOOKUP):
            q.text = previous.text
            q.limit, q.amount = previous.limit, previous.amount

    if not q.account and has(t, "account") and not has(t, "account balances|my account|all account"):
        raise Clarify("Please include the recorded account name.")
    if intent == "budget" and not q.category and re.search(
        r"\bmy (?!monthly |overall |total |current |remaining |entire |spending |budget)\w+ budget\b", t
    ):
        raise Clarify("Please include a recorded budget category.")
    if not q.category:
        specific = re.search(r"\bon (?!\d|track|my account)", PERIOD.sub("", t).strip())
        if ((specific and intent in {"expense", "transactions", "simulate"})
                or (intent == "breakdown" and has(t, "percentage|share|proportion"))
                or (intent == "simulate" and re.search(r"(?:reduce|cut) (?:my )?(?!total )\w+ spending", t))):
            raise Clarify("Please include a recorded category name.")

    q.spans = reporting_periods(q, today)
    projection = intent == "goal" and has(t, "when") and re.search(r"\d", PERIOD.sub("", t))
    if intent in {"purchase", "simulate"} or projection:
        q.amount, q.percent = quantity(t)
        if q.percent and intent != "simulate":
            raise Clarify("Please specify an amount in rupees.")
    if intent == "transactions" and q.text == t:
        transaction_filters(q)
    return q
