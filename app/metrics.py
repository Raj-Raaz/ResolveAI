"""One anonymous measurement per chat turn, including streamed replies."""

import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from time import perf_counter

from langchain_core.callbacks import BaseCallbackHandler
from psycopg import Error
from psycopg.rows import dict_row
from starlette.concurrency import run_in_threadpool

current = ContextVar("chat_metrics", default=None)
logger = logging.getLogger(__name__)


def setup(pool):
    with pool.connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS resolveai.chat_metrics (
                recorded_at timestamptz DEFAULT now(),
                duration_ms integer NOT NULL, first_text_ms integer,
                outcome text NOT NULL, escalated boolean NOT NULL,
                calls integer NOT NULL, tokens integer NOT NULL
            )
        """)


def outcome(value):
    turn = current.get()
    if turn is not None:
        turn["outcome"] = value


def escalated():
    turn = current.get()
    if turn is not None:
        turn["escalated"] = True


class Usage(BaseCallbackHandler):
    def on_chat_model_start(self, serialized, messages, **kwargs):
        turn = current.get()
        if turn is not None:
            turn["calls"] += 1

    def on_llm_end(self, response, **kwargs):
        turn = current.get()
        if turn is not None:
            usage = response.generations[0][0].message.usage_metadata or {}
            turn["tokens"] += usage.get("total_tokens", 0)


def save(pool, turn):
    try:
        with pool.connection(timeout=1) as db:
            db.execute(
                """
                INSERT INTO resolveai.chat_metrics
                    (duration_ms, first_text_ms, outcome, escalated, calls, tokens)
                VALUES (%(duration)s, %(first)s, %(outcome)s, %(escalated)s, %(calls)s, %(tokens)s)
            """,
                turn,
            )
    except Error:
        logger.warning("Could not save chat metrics")


@asynccontextmanager
async def track(pool):
    turn = dict.fromkeys(["calls", "tokens"], 0)
    turn.update(outcome="answered", first=None, escalated=False)
    token = current.set(turn)
    start = perf_counter()

    def visible():
        if turn["first"] is None:
            turn["first"] = round((perf_counter() - start) * 1000)

    try:
        yield visible
    except BaseException:
        turn["outcome"] = "error"
        raise
    finally:
        current.reset(token)
        turn["duration"] = round((perf_counter() - start) * 1000)
        await run_in_threadpool(save, pool, turn)


def summary(pool):
    with pool.connection() as db, db.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT count(*) AS requests,
                avg(duration_ms) AS average_ms,
                percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
                percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms,
                avg(first_text_ms) AS first_ms,
                count(*) FILTER (WHERE outcome = 'answered') AS answered,
                count(*) FILTER (WHERE outcome = 'blocked') AS blocked,
                count(*) FILTER (WHERE outcome IN ('fallback','limited')) AS fallbacks,
                count(*) FILTER (WHERE outcome = 'limited') AS limited,
                count(*) FILTER (WHERE outcome = 'error') AS errors,
                count(*) FILTER (WHERE escalated) AS escalations,
                coalesce(sum(calls),0) AS calls, coalesce(sum(tokens),0) AS tokens
            FROM resolveai.chat_metrics
            WHERE recorded_at >= now() - interval '24 hours'
        """)
        return cur.fetchone()
