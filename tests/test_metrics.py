from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app import agents, metrics
from app.auth import create_token
from app.main import app


def headers(role="customer"):
    return {"Authorization": "Bearer " + create_token("TEST1", role)}


def test_metrics_reviewer_only():
    with (
        TestClient(app) as client,
        patch("app.auth.get_connection"),
        patch.object(metrics, "summary", return_value={"requests": 3}),
    ):
        assert client.get("/reviewer/metrics", headers=headers()).status_code == 403
        assert client.get("/reviewer/metrics", headers=headers("reviewer")).json() == {
            "requests": 3
        }


def test_stream_counts_once(recorded_turns):
    def stream(*_):
        callback = metrics.Usage()
        callback.on_chat_model_start({}, [])
        message = AIMessage(
            content="Hello",
            usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10},
        )
        callback.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
        yield {"delta": "Hello. "}
        yield {"answer": "Hello. Your order is on its way."}

    with TestClient(app) as client, patch("app.main.stream_team", stream):
        response = client.post(
            "/chat/stream", headers=headers(), json={"message": "Track my order"}
        )
        assert response.status_code == 200
    (turn,) = recorded_turns
    assert turn["outcome"] == "answered"
    assert turn["calls"] == 1 and turn["tokens"] == 10
    assert 0 <= turn["first"] <= turn["duration"]
    assert set(turn) == {"outcome", "calls", "tokens", "duration", "first", "escalated"}


def test_rate_limit_and_guardrail_are_separate(recorded_turns):
    def limited(*_):
        error = RuntimeError()
        error.status_code = 429
        return agents.model_error(error)

    with TestClient(app) as client, patch("app.main.ask_team", limited):
        for text in ["Where is my order?", "Should I share my password?"]:
            assert (
                client.post("/chat", headers=headers(), json={"message": text}).status_code == 200
            )
    assert [turn["outcome"] for turn in recorded_turns] == ["limited", "blocked"]


def test_failed_chat_recorded(recorded_turns):
    with (
        TestClient(app) as client,
        patch("app.main.ask_team", side_effect=ValueError("failed")),
        pytest.raises(ValueError, match="failed"),
    ):
        client.post("/chat", headers=headers(), json={"message": "Where is my order?"})
    assert recorded_turns[0]["outcome"] == "error"
