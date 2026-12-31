"""Replay routing decisions without calling Groq."""

from unittest.mock import patch

import pytest

from app import agents


def make_plan(question, **fields):
    plan = {
        "sentiment": "neutral",
        "language": "English",
        "complaint": "",
        "request": question,
        "sections": [],
        "focus": "general",
        "escalation": "none",
        "evidence": "",
        "action": "none",
        "reason": "",
    }
    plan.update(fields)
    return agents.Understanding(**plan)


def route(question, **fields):
    state = {"question": question, "order_id": "ORD900005", "ticket_id": "TKT1"}
    with patch.object(agents, "interpret", return_value=make_plan(question, **fields)):
        return agents.supervisor(state)


@pytest.mark.parametrize("question", ["Product name?", "Kab deliver hua tha?", "Any discount?"])
def test_followup_ignores_stale_latest_order(db, question):
    result = route(question, focus="latest_order", evidence="latest order", sections=["summary"])
    assert result["order_id"] == "ORD900005"
    db.execute.assert_not_called()


def test_explicit_latest_order(db):
    db.execute.return_value.fetchone.return_value = ("ORD900004",)
    db.execute.return_value.fetchall.return_value = [("ORD900004: Processing",)]
    result = route("What is my latest order?", focus="latest_order", evidence="latest order")
    assert result["order_id"] == "ORD900004"
    assert result["ticket_id"] == ""


def test_return_window_is_not_a_ticket_lookup(db):
    result = route("Iska return period kitna hai?", action="check_return", sections=["tickets"])
    assert result["understanding"]["sections"] == ["returns"]
    assert result["route"] == "orders"
    db.execute.assert_not_called()


@pytest.mark.parametrize(
    "message", ["Iska return period kitna hai?", "Isko kitne din mein return kar sakte hain?"]
)
def test_window_overrides_incorrect_status_plan(db, message):
    result = route(message, action="return_status", sections=["tickets"])
    assert result["understanding"]["action"] == "check_return"
    db.execute.assert_not_called()


def test_json_fallback_after_invalid_plan():
    plan = make_plan("Product name?", sections=["products"])
    with patch.object(agents, "structured") as strict, patch.object(agents, "get_llm") as llm:
        strict.return_value.invoke.side_effect = ValueError("Invalid JSON")
        parse = llm.return_value.with_structured_output
        parse.return_value.invoke.side_effect = [ValueError("Invalid tool call"), plan]
        assert agents.interpret({"question": "Product name?"}, [], {}, "") == plan
        assert [c.kwargs["method"] for c in parse.call_args_list] == [
            "function_calling",
            "json_mode",
        ]


def test_ticket_without_order_preserves_selected_order(db):
    db.execute.return_value.fetchone.return_value = ("TKT1", None, "Open", False, None)
    result = route("Latest ticket?", focus="latest_ticket")
    assert result["order_id"] == "ORD900005"


def test_refund_does_not_replay_return_ticket(db):
    result = route("Has my refund been initiated?", focus="refund", sections=["tickets"])
    assert result["understanding"]["sections"] == ["refunds"]
    assert result["ticket_id"] == ""


def test_replacement_scoped_to_selected_order(db):
    db.execute.return_value.fetchone.return_value = None
    result = route("Any update on my replacement?", action="replacement_status")
    assert db.execute.call_args.args[1] == ["TEST1", "ORD900005", "Replacement"]
    assert "No matching replacement" in result["answers"][0]


def test_resolved_case_allows_new_handoff(db):
    db.execute.return_value.fetchone.return_value = (
        "TKT1",
        "ORD900005",
        "Resolved",
        True,
        "Closed",
    )
    result = route("I need human support", escalation="requested")
    assert result["route"] == "confirm"
    assert result["ticket_id"] == ""
