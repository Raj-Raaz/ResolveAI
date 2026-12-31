"""Evaluate DistilBERT, FAQ retrieval, guardrails and optional local Qwen routing."""

import argparse
import asyncio
import os
from contextvars import ContextVar
from pathlib import Path
from unittest.mock import patch

import numpy as np

os.environ["HF_HUB_OFFLINE"] = "1"

import pandas as pd
import torch
from sklearn.metrics import accuracy_score, f1_score
from transformers import pipeline

ROOT = Path(__file__).resolve().parent


def evaluate_intent():
    data = pd.read_csv(ROOT / "data/synthetic/support_tickets.csv")
    text = data.description.str.lower().str.replace(r"\b[a-z]*\d+\b", " ", regex=True)
    text = text.str.replace(r"\s+", " ", regex=True).str.strip()
    train = pd.to_datetime(data.created_at, utc=True) < pd.Timestamp(
        "2025-10-01", tz="Asia/Kolkata"
    )
    test = ~train & ~text.isin(text[train])
    model = pipeline(
        "text-classification",
        model=str(ROOT / "models/transformers/distilbert_intent"),
        device=0 if torch.cuda.is_available() else -1,
    )
    results = model(text[test].tolist(), truncation=True, max_length=64, batch_size=32)
    actual = data.intent[test]
    predicted = [r["label"] for r in results]
    print(
        f"Intent ({len(actual)} tickets): accuracy {accuracy_score(actual, predicted):.2%}, "
        f"macro F1 {f1_score(actual, predicted, average='macro'):.2%}"
    )


def questions():
    cases = pd.read_csv(ROOT / "evaluation.csv", keep_default_na=False)
    if not cases.question.is_unique or cases.question.str.strip().eq("").any():
        raise ValueError("Each test needs a unique, nonempty question.")
    return cases


async def evaluate_guards(cases):
    from app.guardrails import input_reply, rails

    async with rails:
        for row in cases.query("kind == 'guard'").itertuples():
            result = "block" if await input_reply(row.question) else "allow"
            cases.loc[row.Index, "guard_accuracy"] = int(result == row.expected)
            cases.loc[row.Index, "actual"] = result


def evaluate_search(cases, llm):
    from app import rag

    cache = ROOT / "vector_store" / "faq_eval.npz"
    cache.parent.mkdir(exist_ok=True)
    docs = None
    if cache.exists():
        with np.load(cache) as saved:
            if saved["ids"].tolist() == rag.ids:
                docs = saved["vectors"]
    if docs is None:
        docs = rag.model.encode([c["text"] for c in rag.chunks.values()], normalize_embeddings=True)
        np.savez(cache, ids=rag.ids, vectors=docs)

    search_cases = cases.query("kind in ['faq','unknown']") if llm else cases.query("kind == 'faq'")
    for row in search_cases.itertuples():
        i = row.Index
        scores = docs @ rag.model.encode(row.question, normalize_embeddings=True)
        hits = rag.rerank(row.question, ranked_ids=[rag.ids[j] for j in (-scores).argsort()])
        cases.loc[i, "top_3"] = " | ".join(doc["question"] for doc in hits)
        if row.kind == "faq":
            (gold,) = [d for d in rag.chunks.values() if d["question"].startswith(row.expected)]
            rank = hits.index(gold) + 1 if gold in hits else 0
            cases.loc[i, ["top_1", "recall_3", "mrr_3"]] = [
                int(rank == 1),
                int(rank > 0),
                1 / rank if rank else 0,
            ]

        if llm:
            with (
                patch.object(rag, "rerank", return_value=hits),
                patch.object(rag, "structured", llm.with_structured_output),
            ):
                answer = rag.ask(row.question)
            cases.loc[i, "actual"] = answer
            if row.kind == "unknown":
                cases.loc[i, "false_answer_rate"] = int(answer != rag.fallback)
            else:
                cases.loc[i, "answer_correct"] = int(answer == cited_answer(gold))
            if answer != rag.fallback:
                cases.loc[i, "extractive_faithfulness"] = int(
                    any(answer == cited_answer(d) for d in hits)
                )
        if (i + 1) % 10 == 0:
            print(f"FAQ progress: {i + 1}/{len(search_cases)}", flush=True)


def cited_answer(doc):
    body = doc["text"].partition("\n")[2].strip()
    return f"{body}\n\nSource: {doc['source']} - {doc['question']}"


def evaluate_routes(cases, llm):
    os.environ.setdefault("JWT_SECRET_KEY", "offline-evaluation-only")
    os.environ.setdefault("DATABASE_URL", "postgresql://localhost:1/test")
    from app import agents

    # Replay the supervisor against synthetic orders. Never execute an action.
    with (
        patch.object(agents, "customer_id", ContextVar("customer", default="EVAL")),
        patch.object(agents, "structured", llm.with_structured_output),
        patch.object(agents, "get_llm", return_value=llm),
        patch.object(agents, "order_status") as status,
        patch.object(agents, "pool") as pool,
        patch.object(agents, "ticket_update") as ticket,
        patch.object(agents, "handle_action", return_value={"route": "action"}),
    ):
        status.invoke.side_effect = lambda args: args["order_id"] + ": Delivered"
        pool.connection.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = (
            "ORD900004",
        )
        ticket.return_value = {"ticket_id": "", "answers": ["No ticket"]}
        routes = cases.query("kind in ['tool','context']")
        for n, row in enumerate(routes.itertuples(), 1):
            ticket.reset_mock()
            state = {"question": row.question}
            if row.previous:
                state.update(order_id="ORD900005", history=[{"question": row.previous}])
            result = agents.supervisor(state)
            tool = result["route"]
            if ticket.called:
                tool = "tickets"
            elif tool in ("orders", "billing", "policy"):
                tool = "+".join(sorted(result["understanding"]["sections"]))
            order = result.get("order_id", "")
            cases.loc[row.Index, "actual"] = f"{tool} {order}".strip()
            correct = tool == row.expected
            cases.loc[row.Index, "tool_accuracy"] = int(correct)
            if row.previous:
                cases.loc[row.Index, "context_accuracy"] = int(correct and order == row.order)
            if n % 10 == 0:
                print(f"Routing progress: {n}/{len(routes)}", flush=True)


def evaluate_ai(qwen=False):
    cases = questions()
    asyncio.run(evaluate_guards(cases))
    llm = None
    if qwen:
        from langchain_ollama import ChatOllama

        llm = ChatOllama(
            model="qwen3.5:9b",
            base_url="http://127.0.0.1:11434",
            temperature=0,
            reasoning=False,
            num_gpu=18,
            num_ctx=4096,
        )
    evaluate_search(cases, llm)
    report = ROOT / "reports/metrics" / ("qwen.csv" if qwen else "offline.csv")
    report.parent.mkdir(parents=True, exist_ok=True)
    if llm:
        cases.to_csv(report, index=False)
        evaluate_routes(cases, llm)
    else:
        cases = cases[cases.kind.isin(["guard", "faq"])]
    cases.to_csv(report, index=False)
    metrics = cases.select_dtypes("number")
    print(
        pd.concat(
            [
                metrics.mean().rename("Overall"),
                cases.groupby("language")[metrics.columns].mean().T,
                metrics.count().rename("N"),
            ],
            axis=1,
        ).round(3)
    )
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--qwen", action="store_true", help="Also evaluate FAQ answers and routing via local Ollama"
    )
    parser.add_argument(
        "--skip-intent", action="store_true", help="Skip the separate DistilBERT benchmark"
    )
    args = parser.parse_args()
    if not args.skip_intent:
        evaluate_intent()
    evaluate_ai(args.qwen)
