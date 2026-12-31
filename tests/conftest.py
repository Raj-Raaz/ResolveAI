"""Keep workflow tests separate from Neon, Groq and model downloads."""

import os
import sys
from importlib import import_module
from unittest.mock import MagicMock, patch

import pytest
from langgraph.checkpoint.memory import InMemorySaver

os.environ.update(
    DATABASE_URL="postgresql://localhost:1/test",
    GROQ_API_KEY="",
    JWT_SECRET_KEY="local-test-key-only-" * 3,
    HF_HUB_OFFLINE="1",
)

# These modules normally load models and sync the FAQ index at import.
for name in ("app.rag", "app.predictions"):
    sys.modules[name] = MagicMock()

memory = InMemorySaver()
memory.setup = lambda: None
with (
    patch("transformers.pipeline"),
    patch("langgraph.checkpoint.postgres.PostgresSaver", return_value=memory),
):
    from app import agents

    import_module("app.main")  # Load FastAPI while model loading is patched.


@pytest.fixture
def db(monkeypatch):
    conn = MagicMock()
    conn.__enter__.return_value = conn
    monkeypatch.setattr(agents, "get_connection", lambda: conn)
    pool = MagicMock()
    pool.connection.return_value = conn
    monkeypatch.setattr(agents, "pool", pool)
    monkeypatch.setattr(
        agents, "refund_app", agents.refund_graph.compile(checkpointer=InMemorySaver())
    )
    token = agents.customer_id.set("TEST1")
    yield conn
    agents.customer_id.reset(token)


@pytest.fixture(autouse=True)
def recorded_turns(monkeypatch):
    turns = []
    monkeypatch.setattr(agents.metrics, "setup", lambda pool: None)
    monkeypatch.setattr(agents.metrics, "save", lambda pool, turn: turns.append(turn))
    return turns
