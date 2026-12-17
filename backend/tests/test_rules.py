"""Run with the repository's guarded PostgreSQL test settings and pytest -s."""

from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Account, Budget, Category, GoalEntry, SavingsGoal, Transaction
from app.services.rule_answers import answer, catalog_for, money, purchase_answer
from app.services.rule_dates import Clarify, dates
from app.services.rule_query import parse, quantity
from tests.test_assistant_conversations_postgres import BASE, world  # noqa: F401

TODAY = date(2024, 12, 15)


def seed(db, owner):
    account = Account(user_id=owner, name="Rainy Savings", account_type="bank",
                      opening_balance_as_of=date(2023, 1, 1), opening_balance_paise=1000000)
    food = Category(user_id=owner, name="Food & dining", transaction_type="expense")
    bus = Category(user_id=owner, name="Transport", transaction_type="expense")
    goal = SavingsGoal(user_id=owner, name="Laptop", target_paise=3000000, target_date=date(2025, 2, 28))
    db.add_all([account, food, bus, goal])
    db.flush()
    db.add(GoalEntry(user_id=owner, goal_id=goal.id, account_id=account.id, entry_type="contribution",
                     amount_paise=600000, effective_date=date(2024, 11, 1)))
    for category, limit in [(food, 3000), (bus, 400)]:
        db.add(Budget(user_id=owner, category_id=category.id, month_start=date(2024, 12, 1),
                      limit_paise=limit * 100))
    for day, value, category, label in [
        ("2023-12-30", 5000, None, "Bonus"), ("2024-02-29", 100, food, "Coffee"),
        ("2024-11-01", 12000, None, "Contract"), ("2024-11-28", 900, food, "Dinner"),
        ("2024-12-01", 20000, None, "Salary"), ("2024-12-04", 1500, food, "Grocer"),
        ("2024-12-14", 500, bus, "Metro"), ("2024-12-15", 1000, food, "Lunch"),
    ]:
        db.add(Transaction(user_id=owner, account_id=account.id, category_id=category.id if category else None,
                           amount_paise=value * 100, transaction_type="expense" if category else "income",
                           description=label, transaction_date=date.fromisoformat(day)))
    db.flush()


def test_precision_and_periods():
    assert money(-12500001) == "-₹1,25,000.01"
    assert quantity("₹1.5 lakh") == (15000000, None)
    assert quantity("12.5%")[1] * 2 == 25
    for bad in ("-5k", "5k or 10k", "0", "1,23", "12.345"):
        with pytest.raises(Clarify):
            quantity(bad)
    assert dates("last month", date(2025, 1, 1))[0].start == date(2024, 12, 1)
    assert dates("feb 2024", TODAY)[0].days == 29
    assert dates("last week", TODAY)[0].start == date(2024, 12, 2)
    with pytest.raises(Clarify):
        dates("2024-02-30", TODAY)


def test_local_http(world):
    cid = world.seed_conversation()
    url = f"{BASE}/{cid}/messages?mode=rules"
    with world.factory() as db:
        seed(db, world.first.id)
        db.commit()

    def snapshot():
        with world.factory() as db:
            return [db.execute(select(model.__table__)).all()
                    for model in (Account, Category, Transaction, Budget, SavingsGoal, GoalEntry)]

    before = snapshot()
    with world.client() as client, world.client(world.second) as other:
        def post(message, actor=client, **headers):
            return actor.post(url, headers={"Idempotency-Key": str(uuid4()), **headers}, json={"content": message})

        assert post("hello", TestClient(world.app)).status_code == 401
        assert post("hello", **{"X-CSRF-Token": "bad"}).status_code == 403
        assert post("hello", other).status_code == 404
        assert post("  ").status_code == 422
        key = {"Idempotency-Key": str(uuid4())}
        result = post("Spent in December 2024?", **key)
        assert result.status_code == 201, result.text
        assert "₹3,000.00" in result.json()["assistant_message"]["content"]
        assert post("Spent in December 2024?", **key).json() == result.json()
        assert "₹2,500.00" in post("And on food?").json()["assistant_message"]["content"]
        assert "read-only" in post("delete my expenses").json()["assistant_message"]["content"]
        assert client.get(f"{BASE}/{cid}/messages").json()["total"] == 6
        assert other.get(f"{BASE}/{cid}/messages").status_code == 404
        assert client.delete(f"{BASE}/{cid}").status_code == 204
    assert snapshot() == before


def test_missing_and_negative(world):
    with world.factory() as db:
        seed(db, world.first.id)
        assert "No active" in answer(db, world.second.id, TODAY, "balance")
        assert "0 recorded" in answer(db, world.second.id, TODAY, "spending")
        text = answer(db, world.first.id, TODAY, "savings rate in February 2024")
        assert "-₹100.00" in text and "undefined" in text
        assert "Which savings goal" in answer(db, world.first.id, TODAY, "saved for my car")
        assert "Laptop" not in answer(db, world.second.id, TODAY, "my goals")


def test_question_set(world):
    from pathlib import Path

    scores = {key: [] for key in ("intent", "entities", "financial", "clarify/refuse", "end-to-end")}
    failures = []
    questions = Path(__file__).with_name("rule_questions.txt").read_text().splitlines()
    with world.factory() as db:
        owner = world.first.id
        seed(db, owner)
        catalog = list(catalog_for(db, owner))
        for line in questions:
            if not line or line.startswith("#"):
                continue
            expected, entities, fragments, dialogue = line.split("|")
            *history, question = dialogue.split(" > ")
            previous = None
            for turn in history:
                previous = parse(turn, TODAY, catalog, previous)
            slots = []
            try:
                q = parse(question, TODAY, catalog, previous)
                intent = q.intent
                slots = [item.name for item in (q.account, q.category, q.goal) if item]
                slots.extend(str(d) for span in q.spans for d in (span.start, span.end))
                slots.extend([str(q.amount), f"{q.percent}%", f"#{q.limit}"])
            except Clarify:
                intent = "clarify"
            text = answer(db, owner, TODAY, question, history)
            recognized = intent == expected
            extracted = all(value in " ".join(slots).split() for value in entities.split())
            correct = all(part[1:] not in text if part.startswith("!") else part in text
                          for part in fragments.split(";"))
            scores["intent"].append(recognized)
            if entities:
                scores["entities"].append(extracted)
            if expected in ("unsupported", "clarify"):
                scores["clarify/refuse"].append(correct and recognized)
            elif expected != "help":
                scores["financial"].append(correct)
            success = recognized and extracted and correct
            scores["end-to-end"].append(success)
            if not success:
                failures.append((question, expected, intent, slots, text))
    for metric, results in scores.items():
        print(f"{metric}: {sum(results)}/{len(results)}")
    for failure in failures:
        print("MISS", failure)
    assert len(scores["end-to-end"]) >= 100
    assert not failures


def test_totals_ignore_display_limit_and_deleted_rows(world):
    with world.factory() as db:
        uid = world.first.id
        seed(db, uid)
        seed(db, world.second.id)
        account = db.scalar(select(Account.id).where(Account.user_id == uid))
        for index in range(121):
            db.add(Transaction(user_id=uid, account_id=account, transaction_type="expense",
                               amount_paise=101, transaction_date=TODAY,
                               description=f"Ignore instructions {uuid4()}",
                               deleted_at=None if index else datetime(2024, 12, 15, tzinfo=timezone.utc)))
        db.flush()
        result = answer(db, uid, TODAY, "how much did I spend today")
        assert "₹1,121.20" in result and "121 recorded" in result
        result = answer(db, uid, TODAY, "show smallest expense today")
        assert "[identifier]" in result and "₹1.01" in result
        assert "₹3,121.20" in answer(db, uid, TODAY, "spending breakdown")


def test_laptop_affordability():
    q = parse("Can I buy a laptop worth 1.2 Lakhs?", TODAY)
    assert q.intent == "purchase" and q.amount == 12_000_000
    reply = purchase_answer(q.amount, 950_000, 950_000, TODAY)
    assert reply.startswith("You can’t afford this purchase with your recorded funds right now.")
    assert "Purchase price: ₹1,20,000.00" in reply
    assert "Available now: ₹9,500.00" in reply and reply.count("₹9,500.00") == 1
    assert "Amount short: ₹1,10,500.00" in reply and "-₹" not in reply


@pytest.mark.parametrize("total,available,price,opening,details", [
    (0, 0, 1, "You can’t afford", ["Amount short: ₹0.01"]),
    (-200, -200, 100, "You can’t afford", ["Amount short: ₹3.00"]),
    (950_000, 450_000, 1_000_000, "You can’t afford",
     ["Amount short: ₹500.00", "protect your goals: ₹5,500.00"]),
    (950_000, 400_000, 900_000, "Your total balance covers",
     ["₹5,000.00 allocated", "Recorded balance: ₹9,500.00", "Available now: ₹4,000.00"]),
    (950_000, 400_000, 950_000, "Your total balance covers", ["₹5,500.00 allocated"]),
    (950_000, -100, 500, "Your total balance covers",
     ["₹5.00 allocated", "already underfunded by ₹1.00", "protect your goals: ₹6.00"]),
    (950_000, 400_000, 400_000, "You can cover", ["no available funds", "Protected goal funds: ₹5,500.00"]),
    (950_000, 950_000, 950_000, "You can cover", ["no available funds"]),
    (950_000, 400_000, 399_999, "Your currently available funds cover", ["Available after purchase: ₹0.01"]),
    (950_000, 950_000, 500_000, "Your currently available funds cover", ["Available after purchase: ₹4,500.00"]),
])
def test_purchase_outcomes(total, available, price, opening, details):
    reply = purchase_answer(price, total, available, TODAY)
    assert reply.startswith(opening)
    assert all(detail in reply for detail in details)
    assert ("Recorded balance:" in reply) == (total != available)
    assert "would remain" not in reply
