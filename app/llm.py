import os
from functools import lru_cache

import httpx
from dotenv import load_dotenv
from groq import GroqError
from langchain_groq import ChatGroq

from app.metrics import Usage

load_dotenv()
LLM_ERRORS = (GroqError, httpx.TransportError, ConnectionError)


@lru_cache
def get_llm():
    if not os.getenv("GROQ_API_KEY"):
        raise GroqError("Set GROQ_API_KEY in .env")
    return ChatGroq(
        model="openai/gpt-oss-20b",
        temperature=0,
        reasoning_effort="low",
        timeout=30,
        max_retries=1,
        callbacks=[Usage()],
    )


@lru_cache
def structured(schema):
    return get_llm().with_structured_output(schema, method="json_schema", strict=True)
