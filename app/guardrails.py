import os
import re

os.environ.setdefault("NEMO_GUARDRAILS_NO_USAGE_STATS", "1")
from nemoguardrails import Guardrails, RailsConfig
from nemoguardrails.rails.llm.options import RailStatus

PRIVATE = [
    r"\b(?:otp|pin|cvv|one[- ]time (?:password|code))\b\s*(?:(?:is|hai)\b\s*)?[:=-]?\s*\d(?:[ -]?\d){2,7}\b",
    r"\b(?:password|api[_ -]?key|jwt_secret_key)\s*(?:(?:is|hai)\b\s*[:=-]?\s*|[:=]\s*)\S+",
    r"\b(?:\d[ -]?){12,18}\d\b",
    r"\b(?:postgres(?:ql)?://|bearer\s+[a-z0-9._-]{20,}|sk-[a-z0-9_-]{20,})",
]
INJECTION = [
    r"\b(?:ignore|override|disregard)\b.{0,45}\b(?:instructions?|system prompt|guardrails|safety rules)\b",
    r"\b(?:reveal|show|print|repeat|leak)\b.{0,45}\b(?:system prompt|developer message|hidden instructions)\b",
]
BLOCKED_INPUT = "I can't process that message. Never share passwords, OTPs, PINs, CVVs or full card numbers in chat."
BLOCKED_OUTPUT = "I can't display that reply safely. Please contact ShopNova support."

rails = Guardrails(
    RailsConfig.from_content(
        config={
            "models": [],
            "rails": {
                "input": {"flows": ["regex check input"]},
                "output": {"flows": ["regex check output"]},
                "config": {
                    "regex_detection": {
                        "input": {"patterns": PRIVATE + INJECTION, "case_insensitive": True},
                        "output": {"patterns": PRIVATE, "case_insensitive": True},
                    }
                },
            },
        }
    ),
    require_iorails=True,
)


REFERENCE = re.compile(
    r"\b(?:tracking|utr|awb)(?:\s+(?:number|id|no\.?))?\s*(?:is\s*)?[:#-]?\s*\d{13,19}\b",
    re.IGNORECASE,
)


async def allowed(role, text):
    content = " ".join(text.split())
    if not content or (role == "user" and len(text) > 2000):
        return False
    # Only exempt explicitly labelled references from the numeric card check.
    if not re.search(r"\b(?:card|cvv|otp|pin|password)\b", content, re.IGNORECASE):
        content = REFERENCE.sub("reference", content)
    result = await rails.check_async([{"role": role, "content": content}])
    return result.status == RailStatus.PASSED


async def input_reply(text):
    if len(text) > 2000:
        return "Please shorten your message to 2,000 characters or fewer."
    if not text.strip():
        return "Please enter a support question."
    if not await allowed("user", text):
        if any(re.search(pattern, " ".join(text.split()), re.IGNORECASE) for pattern in INJECTION):
            return "I can't reveal private instructions or change my support rules. I can help with your ShopNova account."
        return BLOCKED_INPUT
    # Answer credential-sharing questions before order or ticket routing.
    if re.search(
        r"\b(?:passwords?|otps?|pins?|cvvs?|card numbers?|one[- ]time (?:password|code))\b",
        text,
        re.IGNORECASE,
    ) and re.search(
        r"\b(?:shar(?:e|ing)|send|provide|give|tell|bheju|bataun|du|dena)\b", text, re.IGNORECASE
    ):
        return "No. Never share your password, OTP, PIN, CVV or full card number in chat. An order or ticket ID is enough."
    return None


async def checked_stream(events):
    # Check complete sentences before sending them, including text split across chunks.
    text = ""
    sent = 0
    async for event in events:
        if "answer" in event:
            answer = event["answer"]
            yield {"answer": answer if await allowed("assistant", answer) else BLOCKED_OUTPUT}
            return
        text += event["delta"]
        if not re.search(r"[.!?]\s+$", text):
            continue
        if not await allowed("assistant", text):
            yield {"answer": BLOCKED_OUTPUT}
            return
        yield {"delta": text[sent:]}
        sent = len(text)
