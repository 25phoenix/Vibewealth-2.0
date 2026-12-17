"""Read-only financial answers. Each request runs in one consistent snapshot."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select

from app.models import Account, Category, GoalEntry, SavingsGoal, Transaction as Tx
from app.services import accounts, budgets, goals
from app.services.rule_dates import Clarify, Period, shift
from app.services.rule_query import (
    HELP, RANK, UNSUPPORTED, UUID_TEXT, Entity, Query, has, parse,
)


def money(paise):
    whole, fraction = divmod(abs(int(paise)), 100)
    groups = [str(whole)[-3:]]
    prefix = str(whole)[:-3]
    while prefix:
        groups.insert(0, prefix[-2:])
        prefix = prefix[:-2]
    return f"{'-' if paise < 0 else ''}₹{','.join(groups)}.{fraction:02d}"


def rounded(value):
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def catalog_for(db, owner):
    for model, kind, active in (
        (Account, "account", Account.archived_at.is_(None)),
        (SavingsGoal, "goal", SavingsGoal.deleted_at.is_(None)),
        (Category, "category", Category.archived_at.is_(None)),
    ):
        columns = [model.id, model.name]
        if model is Category:
            columns.append(Category.transaction_type)
        for row in db.execute(select(*columns).where(model.user_id == owner, active)):
            yield Entity(kind, *row)


def scope(owner, q, span=None):
    filters = [Tx.user_id == owner, Tx.deleted_at.is_(None)]
    if span:
        filters.append(Tx.transaction_date.between(span.start, span.end))
    if q.account:
        filters.append(Tx.account_id == q.account.id)
    if q.category:
        filters.append(Tx.category_id == q.category.id)
    return filters


def totals(db, owner, q, span):
    row = db.execute(select(*[
        expr.filter(Tx.transaction_type == kind)
        for kind in ("income", "expense")
        for expr in (func.sum(Tx.amount_paise), func.count())
    ]).where(*scope(owner, q, span))).one()
    return tuple(int(n or 0) for n in row)


def flow_answer(db, owner, today, q):
    lines, values, counts = [], [], []
    for span in q.spans:
        income, received, expense, paid = totals(db, owner, q, span)
        amount, count = {"income": (income, received), "expense": (expense, paid),
                         "savings": (income - expense, received + paid)}[q.intent]
        values.append(amount)
        counts.append(count)
        label = {"expense": "Spent", "income": "Income", "savings": "Net savings"}[q.intent]
        lines.append(f"{span.label}\n{label} {money(amount)} across {count} recorded transaction{'' if count == 1 else 's'}.")
        if q.intent == "savings":
            rate = f"{Decimal(amount) * 100 / income:.1f}%" if income else "undefined with zero income"
            lines.append(f"Income {money(income)} minus expenses {money(expense)}. Savings rate {rate}.")
        if "average" in q.text or "daily" in q.text:
            lines.append(f"Daily average {money(rounded(Decimal(amount) / span.days))} over {span.days} calendar days.")
    if len(values) == 2:
        change = values[1] - values[0]
        if all(counts):
            direction = "higher" if change > 0 else "lower"
            lines.append(f"The later total is {money(abs(change))} {direction}." if change else "The totals match.")
        else:
            lines.append("Insufficient records for a reliable comparison.")
        if any(s.partial for s in q.spans):
            lines.append("The current period is incomplete.")
    elif has(q.text, r"months|trend") and q.intent != "savings":
        span = q.spans[0]
        month = func.date_trunc("month", Tx.transaction_date)
        rows = db.execute(select(month, func.sum(Tx.amount_paise)).where(
            *scope(owner, q, span), Tx.transaction_type == q.intent).group_by(month).order_by(month))
        amounts = {key.date(): value for key, value in rows}
        cursor = span.start.replace(day=1)
        while cursor <= span.end and len(lines) < 15:
            lines.append(f"{cursor:%b %Y} — {money(amounts[cursor]) if cursor in amounts else 'No records'}")
            cursor = shift(cursor, 1)
    return "\n".join(lines)


def breakdown(db, owner, today, q):
    span = q.spans[0]
    amount = func.sum(Tx.amount_paise)
    query = select(Category.name, amount, func.sum(amount).over()).outerjoin(
        Category, (Category.id == Tx.category_id) & (Category.user_id == owner)
    ).where(Tx.user_id == owner, Tx.deleted_at.is_(None), Tx.transaction_type == "expense",
            Tx.transaction_date.between(span.start, span.end))
    if q.account:
        query = query.where(Tx.account_id == q.account.id)
    grouped = query.group_by(Tx.category_id, Category.name).order_by(
        amount.asc() if has(q.text, "lowest|least|smallest") else amount.desc(), Category.name)
    if q.category:
        _, _, total, _ = totals(db, owner, Query("expense", "", [], account=q.account), span)
        _, _, value, _ = totals(db, owner, q, span)
        rows = [(q.category.name, value, total)] if total else []
    else:
        rows = db.execute(grouped.limit(11)).all()
    if not rows:
        return f"{span.label}\nNo recorded expenses to break down."
    lines = [f"{span.label}\nTotal spending {money(rows[0][2])}"]
    if len(rows) > 10:
        lines.append("Showing 10 categories. Shares use all spending.")
    for name, value, total in rows[:10]:
        lines.append(f"{name or 'Uncategorized'} — {money(value)} ({Decimal(value)*100/total:.1f}%)")
    return "\n".join(lines)


def transactions(db, owner, today, q):
    span = q.spans[0] if q.spans else Period(date.min, today)
    filters = scope(owner, q, span)
    if q.flow:
        filters.append(Tx.transaction_type == q.flow)
    if q.amount:
        filters.append(Tx.amount_paise < q.amount if has(q.text, "below|under|less than") else Tx.amount_paise > q.amount)
    order = [Tx.transaction_date.desc(), Tx.created_at.desc(), Tx.id]
    if has(q.text, RANK):
        order.insert(0, Tx.amount_paise.asc() if has(q.text, "smallest|lowest|least") else Tx.amount_paise.desc())
    rows = db.execute(select(Tx.transaction_date, Tx.transaction_type, Tx.description, Tx.amount_paise)
                      .where(*filters).order_by(*order).limit(q.limit))
    lines = [f"{day} · {kind} · {money(value)} — {' '.join(description.split())}"
             for day, kind, description, value in rows]
    label = span.label if q.spans else f"All history through {today}"
    return label + "\n" + ("\n".join(lines) or "No matching transactions.")


def purchase_answer(price: int, total: int, available: int, today: date, account=None) -> str:
    """Available already excludes all goal allocations. Compare both balances independently."""
    details = [f"Purchase price: {money(price)}"]
    if total != available:
        details.append(f"Recorded balance: {money(total)}")
    details.append(f"Available now: {money(available)}")

    if price > total:
        conclusion = "You can’t afford this purchase with your recorded funds right now."
        details.append(f"Amount short: {money(price - total)}")
        if total != available:
            details.append(f"Shortfall if you protect your goals: {money(price - available)}")
    elif price > available:
        # An existing allocation deficit is separate from the cost of this purchase.
        used = price - max(available, 0)
        conclusion = (f"Your total balance covers this purchase, but you’d need to use "
                      f"{money(used)} allocated to your savings goals.")
        if available < 0:
            details.append(f"Your goals are already underfunded by {money(-available)}.")
        details.append(f"Shortfall if you protect your goals: {money(price - available)}"
                       if available < 0 else f"Recorded balance after purchase: {money(total - price)}")
    elif price == available:
        conclusion = "You can cover this purchase, but it would leave you with no available funds."
        if total != available:
            details.append(f"Protected goal funds: {money(total - price)}")
    else:
        conclusion = "Your currently available funds cover this purchase."
        if total != available:
            details.append(f"Recorded balance after purchase: {money(total - price)}")
        details.append(f"Available after purchase: {money(available - price)}")

    scope = f"{account} · " if account else ""
    note = f"{scope}As of {today}. Unrecorded obligations aren’t included."
    return "\n".join([conclusion, "", *details, "", note])


def balance(db, owner, today, q):
    source = accounts.account_balance_statement(user_id=owner, as_of=today,
                                                account_id=q.account.id if q.account else None).subquery()
    cols = source.c
    count, actual, allocated, available, latest = db.execute(select(
        func.count(), func.sum(cols.balance_paise), func.sum(cols.goal_allocated_paise),
        func.sum(cols.available_to_spend_paise), func.max(cols.opening_balance_as_of))).one()
    if not count:
        return "No active accounts recorded."
    if latest > today:
        return "An account opens in the future. I can’t calculate a reliable balance yet."
    if q.intent == "purchase":
        return purchase_answer(q.amount, int(actual), int(available), today, q.account.name if q.account else None)
    lines = [f"As of {today} · Recorded balance {money(actual)}",
             f"Allocated to goals {money(allocated)} · Available {money(available)}"]
    lines.extend(f"{name} — {money(value)}" for name, value in db.execute(
        select(cols.name, cols.balance_paise).order_by(cols.name).limit(12)))
    if count > 12:
        lines.append(f"Showing 12 of {count} accounts.")
    return "\n".join(lines)


def budget_answer(db, owner, today, q):
    span = q.spans[0]
    days = monthrange(span.start.year, span.start.month)[1]
    if span.start.day != 1 or span.end != min(today, span.start.replace(day=days)):
        raise Clarify("Budgets are monthly. Please choose one calendar month.")
    source = budgets.month_snapshot_statement(user_id=owner, month_start=span.start).subquery()
    b = source.c
    query = select(source)
    if q.category:
        query = query.where(b.category_id == q.category.id)
    close = has(q.text, r"close|near|almost|approaching")
    if close:
        query = query.where(b.actual_spending_paise * 5 >= b.limit_paise * 4, b.actual_spending_paise <= b.limit_paise)
    elif has(q.text, r"exceeded|over|overspent|exceeding"):
        query = query.where(b.actual_spending_paise > b.limit_paise)
    lines = []
    for row in db.execute(query.limit(13)):
        spent, limit = int(row.actual_spending_paise), row.limit_paise
        status = f"{money(limit-spent)} left" if spent <= limit else f"{money(spent-limit)} over"
        line = f"{row.category_name or 'Overall'} — {money(spent)} of {money(limit)} · {status}"
        if span.end == today and span.days < days:
            forecast = "within limit" if spent * days <= limit * span.days else "over limit"
            line += f"\nAt the same daily pace, month-end spending would be {forecast}."
        lines.append(line)
    heading = span.label + (" · 80–100% used" if close else "")
    if len(lines) > 12:
        lines[12:] = ["See Budgets for more."]
    return heading + "\n" + ("\n".join(lines) or "No matching budgets.")


def goal_answer(db, owner, today, q):
    net = goals.allocation_statement(user_id=owner, as_of=today).subquery()
    query = select(SavingsGoal, func.coalesce(func.sum(net.c.allocated_paise), 0)).outerjoin(
        net, net.c.goal_id == SavingsGoal.id).where(
        SavingsGoal.user_id == owner, SavingsGoal.deleted_at.is_(None)).group_by(SavingsGoal.id)
    if q.goal:
        query = query.where(SavingsGoal.id == q.goal.id)
    lines = []
    for index, (goal, saved) in enumerate(db.execute(query.order_by(SavingsGoal.name).limit(11))):
        if index == 10:
            lines.append("See Goals for more.")
            break
        left = max(0, goal.target_paise - int(saved))
        lines.append(f"{goal.name} — {money(saved)} of {money(goal.target_paise)} · {money(left)} left")
        if not left:
            lines.append("Target reached.")
        elif goal.target_date and goal.target_date >= today:
            end = goal.target_date
            months = (end.year-today.year)*12 + end.month-today.month + 1
            lines.append(f"To reach it by {end}, allocate {money((left+months-1)//months)} per month "
                         f"starting now ({months} payments, no interest).")
        else:
            lines.append("Set a future deadline for a monthly plan.")
        if "when" in q.text and left:
            first = db.scalar(select(func.min(GoalEntry.effective_date)).where(
                GoalEntry.user_id == owner, GoalEntry.goal_id == goal.id, GoalEntry.effective_date <= today))
            months = (today.year-first.year)*12 + today.month-first.month + 1 if first else 0
            pace = q.amount or (int(saved) // months if months >= 2 else 0)
            if not pace:
                lines.append("I need more history. Try asking when you’ll reach it at ₹5000 per month.")
                continue
            steps = (left + pace - 1) // pace
            basis = "planned" if q.amount else "average net allocation since " + str(first)
            finish = f"{shift(today, steps):%B %Y}" if steps <= 1200 else f"{steps} months"
            lines.append(f"Estimated finish in {finish} at {money(pace)} per month ({basis}), "
                         "assuming monthly payments from next month and no interest.")
    return f"As of {today} · Virtual allocations\n" + ("\n".join(lines) or "No savings goals recorded.")


def simulate(db, owner, today, q):
    if q.amount and has(q.text, "save|saving|less") and has(q.text, "monthly|per month|every month|a month"):
        return (f"At {money(q.amount)} per month you’d save {money(q.amount*12)} over 12 months, "
                "assuming no interest or other changes. No records changed.")
    if not q.percent or not q.flow:
        raise Clarify("Try “Reduce spending by 10%” or “Save ₹5000 every month”.")
    lower = has(q.text, "reduce|cut|less|decreases?|falls?|drops?")
    if not lower and not has(q.text, "increase|increases|more|rises?|grows?"):
        raise Clarify("Should the amount increase or decrease?")
    if lower and q.percent > 100:
        raise Clarify("A reduction cannot exceed 100%.")
    span = q.spans[0]
    income, _, expense, _ = totals(db, owner, q, span)
    base = income if q.flow == "income" else expense
    if not base:
        return f"{span.label}\nNo matching {q.flow} records for this simulation."
    delta = rounded(Decimal(base) * q.percent / 100) * (-1 if lower else 1)
    impact = delta if q.flow == "income" else -delta
    return (f"{span.label}\nWith a {q.percent}% change, {q.flow} would go from {money(base)} to "
            f"{money(base+delta)}. Change in net savings {money(impact)}. "
            "Assumes everything else stays constant. No records changed.")


HANDLERS = {
    "expense": flow_answer, "income": flow_answer, "savings": flow_answer,
    "balance": balance, "purchase": balance, "simulate": simulate, "budget": budget_answer,
    "transactions": transactions, "goal": goal_answer, "breakdown": breakdown,
}


def render(db, owner, today, q):
    if q.intent in ("help", "unsupported"):
        return HELP if q.intent == "help" else UNSUPPORTED
    result = HANDLERS[q.intent](db, owner, today, q)
    if q.intent == "purchase":
        return UUID_TEXT.sub("[identifier]", result)
    names = " · ".join(item.name for item in (q.account, q.category) if item)
    return UUID_TEXT.sub("[identifier]", (names + "\n" if names else "") + result)


def answer(db, owner, today, content, history=()):
    catalog = list(catalog_for(db, owner))
    previous = None
    for message in history:
        try:
            previous = parse(message, today, catalog, previous)
        except Clarify:
            previous = None
    try:
        return render(db, owner, today, parse(content, today, catalog, previous))
    except Clarify as error:
        return str(error)
