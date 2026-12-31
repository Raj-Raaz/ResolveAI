from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from app import agents


@pytest.mark.parametrize(
    "status,shipped,allowed",
    [
        ("Processing", None, True),
        ("Processing", (1,), False),
        ("Delivered", None, False),
        ("Cancelled", None, False),
    ],
)
def test_cancellation(db, status, shipped, allowed):
    db.execute.return_value.fetchone.side_effect = [(status,), shipped]
    assert (agents.check_action(db, "ORD1", "cancel") is None) == allowed


@pytest.mark.parametrize(
    "action,days,allowed",
    [
        ("return", 10, True),
        ("return", 16, False),
        ("replace", 5, True),
        ("replace", 10, False),
    ],
)
def test_eligibility(db, action, days, allowed):
    delivered = datetime.now(UTC) - timedelta(days=days)
    db.execute.return_value.fetchone.side_effect = [
        ("Delivered",),
        (True, 15, True, 7, delivered, True),
    ]
    assert (agents.check_action(db, "ORD1", action, "OI1") is None) == allowed


def test_duplicate_return(db):
    draft = {"order_id": "ORD1", "item_id": "OI1", "action": "return", "reason": "Damaged"}
    db.execute.return_value.fetchone.return_value = ("TKT1",)
    with (
        patch.object(agents, "check_action", return_value=None),
        patch.object(agents, "create_ticket") as create,
    ):
        assert agents.execute_action(draft)[1] == "TKT1"
        create.assert_not_called()


def refund_data(db, amount, duplicate=False, eligible=True):
    db.execute.return_value.fetchone.side_effect = [("Delivered", amount), None, None, (eligible,)]
    db.execute.return_value.fetchall.return_value = [("PAY1", amount, "INR", "Settled", duplicate)]


def test_noneligible_refund_stops_before_review(db):
    refund_data(db, 500, eligible=False)
    with pytest.raises(ValueError, match="Full refund unavailable"):
        agents.request_refund("ORD1", "Partial shipment")


def test_escalation_uses_stored_ticket_id(db):
    db.execute.return_value.fetchone.return_value = ("TKT1a", "Agent1", "Medium")
    result = agents.escalate_ticket({"ticket_id": "tkt1A", "message": "Need help"})
    assert result["ticket_id"] == "TKT1a"
    assert db.execute.call_args.args[1][-1] == "TKT1a"


def test_expiry_uses_indian_time(db):
    delivered = datetime(2024, 1, 1, 21, 0, tzinfo=UTC)
    db.execute.return_value.fetchone.side_effect = [
        ("Delivered",),
        (True, 7, True, 7, delivered, True),
    ]
    assert "09 Jan 2024, 02:30 IST" in agents.check_action(db, "ORD1", "return", "OI1")


def test_refund_at_limit(db):
    refund_data(db, 1000)
    result = agents.request_refund("ORD1", "Damaged")
    assert result["status"] == "Approved (simulated)"


@pytest.mark.parametrize(
    "decision,expected", [("approve", "Approved (simulated)"), ("reject", "Rejected")]
)
def test_refund_human_review(db, decision, expected):
    refund_data(db, Decimal("1000.01"))
    result = agents.request_refund("ORD1", "Damaged")
    assert result["status"] == "Pending"
    review = result["review_id"]
    with pytest.raises(ValueError, match="No pending"):
        agents.resume_refund(review, decision, "OTHER")
    assert agents.resume_refund(review, decision, "TEST1") == expected
    with pytest.raises(ValueError, match="No pending"):
        agents.resume_refund(review, decision, "TEST1")


def test_duplicate_payment_blocked(db):
    refund_data(db, 500, duplicate=True)
    with pytest.raises(ValueError, match="investigation"):
        agents.request_refund("ORD1", "Damaged")


def test_unknown_order_blocked(db):
    db.execute.return_value.fetchone.return_value = None
    with pytest.raises(ValueError, match="Order not found"):
        agents.request_refund("ORD2", "Damaged")
    assert db.execute.call_args.args[1] == ("ORD2", "TEST1")


def test_escalation_needs_consent(db):
    state = {"order_id": "ORD1", "route": "confirm", "understanding": {"handoff_message": "Help"}}
    assert agents.supervisor(dict(state, question="NO"))["route"] == "end"
    assert agents.supervisor(dict(state, question="YES"))["route"] == "handoff"
    db.execute.assert_not_called()


@pytest.mark.parametrize("decision", ["NO", "CONFIRM"])
def test_cancel_confirmation(db, decision):
    draft = {"action": "cancel", "order_id": "ORD1", "reason": "Mistake"}
    db.execute.return_value.fetchone.side_effect = [
        ("Processing",),
        None,
        ("Processing",),
        None,
        (1,),
    ]
    state = agents.handle_action({"question": "Cancel my order"}, draft)
    assert "CONFIRM" in state["answers"][0]
    assert db.execute.call_count == 2
    result = agents.supervisor(dict(state, question=decision))
    if decision == "NO":
        assert db.execute.call_count == 2
    else:
        assert "separate refund review" in result["answers"][0]
        assert "UPDATE resolveai.orders" in db.execute.call_args_list[4].args[0]
