import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, PastDate
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
from transformers import pipeline

from app import agents, metrics
from app.agents import (
    ask_team,
    request_refund,
    resume_refund,
    stream_team,
    submit_ticket,
    thread,
)
from app.auth import (
    authenticate_user,
    create_token,
    customer_id,
    customer_scope,
    get_current_user,
    password_hash,
    require_reviewer,
)
from app.guardrails import BLOCKED_OUTPUT, allowed, checked_stream, input_reply, rails
from app.predictions import (
    customer_segment,
    delivery_forecast,
    ticket_dissatisfaction,
    ticket_forecast,
    ticket_predictions,
)
from app.rag import ask as ask_faq
from app.rag import sync_knowledge
from database.connection import get_connection


class FrontendFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app):
    with agents.agent_runtime() as memory:
        await run_in_threadpool(memory.setup)
        await run_in_threadpool(sync_knowledge)
        await run_in_threadpool(metrics.setup, agents.pool)
        async with rails:
            yield


app = FastAPI(title="ResolveAI", lifespan=lifespan)
ROOT = Path(__file__).resolve().parents[1]
frontend = ROOT / "frontend"
app.mount("/static", FrontendFiles(directory=frontend), name="static")


@app.get("/")
def home():
    return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    return {"status": "healthy"}


private = APIRouter(dependencies=[Depends(customer_scope)])


def fetch_data(query, order_id):
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(query, (order_id, customer_id.get()))
        return cur.fetchall()


@private.get("/orders/{order_id}")
def get_order(order_id: str):
    data = fetch_data(
        """
        SELECT order_id, order_status
        FROM resolveai.orders
        WHERE order_id = %s AND customer_id = %s
    """,
        order_id,
    )

    if not data:
        raise HTTPException(404, "Order not found")
    return data[0]


@private.get("/payments/{order_id}")
def get_payment(order_id: str):
    return fetch_data(
        """
        SELECT payment_id, payment_method, payment_amount, payment_status
        FROM resolveai.payments
        WHERE order_id = %s AND customer_id = %s
    """,
        order_id,
    )


@private.get("/shipments/{order_id}")
def get_shipment(order_id: str):
    return fetch_data(
        """
        SELECT s.shipment_id, s.shipment_status
        FROM resolveai.shipments s
        JOIN resolveai.orders o
        ON s.order_id = o.order_id
        WHERE s.order_id = %s AND o.customer_id = %s
    """,
        order_id,
    )


@private.get("/refunds/{order_id}")
def get_refund(order_id: str):
    return fetch_data(
        """
        SELECT refund_id, refund_status, requested_amount
        FROM resolveai.refunds
        WHERE order_id = %s AND customer_id = %s
    """,
        order_id,
    )


@private.get("/predict/delivery/{order_id}")
def predict_delivery(order_id: str):

    result = delivery_forecast(order_id)
    if not result:
        raise HTTPException(404, "No eligible order found")
    return result


@private.get("/predict/ticket/{ticket_id}")
def predict_ticket(ticket_id: str):

    rows = fetch_data(
        """
        SELECT subcategory, sentiment, channel, priority
        FROM resolveai.support_tickets
        WHERE ticket_id = %s AND customer_id = %s
    """,
        ticket_id,
    )

    if not rows:
        raise HTTPException(404, "Ticket not found")

    return ticket_forecast(rows)


@private.get("/predict/dissatisfaction/{ticket_id}")
def predict_dissatisfaction(ticket_id: str):
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        result = ticket_dissatisfaction(cur, customer_id.get(), ticket_id)
    if not result:
        raise HTTPException(404, "No eligible resolved ticket found")
    return {"dissatisfied": result["dissatisfied"]}


@private.get("/predict/segment")
def predict_segment():
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        segment = customer_segment(cur, customer_id.get())
    if segment is None:
        raise HTTPException(404, "No delivered orders found")
    return {"segment": segment}


@private.get("/reviewer/customers/{owner}/insights")
def customer_insights(owner: str, reviewer: dict = Depends(require_reviewer)):
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return {
            "segment": customer_segment(cur, owner),
            "latest_resolved": ticket_dissatisfaction(cur, owner),
        }


classifier = pipeline(
    "text-classification", model=str(ROOT / "models/transformers/distilbert_intent"), device=-1
)


class TicketInput(BaseModel):
    message: str


@private.post("/predict/intent")
def predict_intent(ticket: TicketInput):

    text = re.sub(r"\b[a-z]*\d+\b", " ", ticket.message.lower())
    text = " ".join(text.split())

    if not text:
        raise HTTPException(422, "Enter a ticket description")

    result = classifier(text, truncation=True, max_length=64)[0]

    return {"intent": result["label"], "score": round(result["score"], 3)}


@private.post("/rag")
async def rag(ticket: TicketInput):
    warning = await input_reply(ticket.message)
    if warning:
        return {"answer": warning}
    answer = await run_in_threadpool(ask_faq, ticket.message)
    return {"answer": answer if await allowed("assistant", answer) else BLOCKED_OUTPUT}


class ChatInput(TicketInput):
    chat_id: UUID | None = None


@private.post("/chat")
async def chat(data: ChatInput):
    chat_id = str(data.chat_id or uuid4())
    async with metrics.track(agents.pool) as visible:
        answer = await input_reply(data.message)
        if answer:
            metrics.outcome("blocked")
        else:
            answer = await run_in_threadpool(ask_team, data.message, chat_id)
            if not await allowed("assistant", answer):
                metrics.outcome("blocked")
                answer = BLOCKED_OUTPUT
        visible()
        return {"chat_id": chat_id, "answer": answer}


@private.post("/chat/stream")
async def chat_stream(data: ChatInput):
    chat_id = str(data.chat_id or uuid4())

    async def events():
        async with metrics.track(agents.pool) as visible:
            warning = await input_reply(data.message)
            if warning:
                metrics.outcome("blocked")
                visible()
                yield json.dumps({"answer": warning}) + "\n"
                return
            chunks = iterate_in_threadpool(stream_team(data.message, chat_id))
            async for event in checked_stream(chunks):
                if event.get("answer") == BLOCKED_OUTPUT:
                    metrics.outcome("blocked")
                if event.get("delta") or event.get("answer"):
                    visible()
                yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"X-Chat-ID": chat_id, "Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


class RefundInput(BaseModel):
    order_id: str
    reason: str


@private.post("/refund-reviews")
def start_review(data: RefundInput):
    try:
        return request_refund(data.order_id, data.reason)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@private.get("/refund-reviews/{review_id}")
def get_review(review_id: UUID):
    return review_details(review_id, customer_id.get())


@private.get("/reviewer/{owner}/refund-reviews/{review_id}")
def inspect_review(owner: str, review_id: UUID, reviewer: dict = Depends(require_reviewer)):
    return review_details(review_id, owner)


def review_details(review_id, owner):
    state = agents.refund_app.get_state(thread("refund", review_id.hex, owner))

    if not state.values:
        raise HTTPException(404, "Review not found")

    return state.values


@private.post("/refund-reviews/{review_id}")
def decide_review(
    review_id: UUID,
    decision: Literal["approve", "reject"],
    owner: str,
    reviewer: dict = Depends(require_reviewer),
):
    if reviewer["sub"] == owner:
        raise HTTPException(403, "You cannot review your own refund")
    try:
        return {"status": resume_refund(review_id.hex, decision, owner)}
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


class NewTicket(TicketInput):
    order_id: str


@private.post("/tickets", status_code=201)
def open_ticket(data: NewTicket):
    try:
        ticket_id = submit_ticket(data.message, order_id=data.order_id)
        return {"ticket_id": ticket_id, "status": "Open"}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@private.post("/tickets/{ticket_id}/escalate")
def escalate(ticket_id: str, data: TicketInput):

    if not data.message.strip():
        raise HTTPException(400, "Enter an escalation reason")

    try:
        ticket_id = submit_ticket(data.message, ticket_id=ticket_id)
        return {"ticket_id": ticket_id, "status": "In Progress", "escalated": True}
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@private.get("/orders")
def order_history():

    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
                SELECT order_id, order_status, total_amount
                FROM resolveai.orders
                WHERE customer_id = %s
                ORDER BY order_datetime DESC
            """,
            (customer_id.get(),),
        )

        return cur.fetchall()


@private.get("/reviewer/metrics")
def chat_metrics(reviewer: dict = Depends(require_reviewer)):
    return metrics.summary(agents.pool)


@private.get("/reviewer/tickets")
def reviewer_tickets(reviewer: dict = Depends(require_reviewer)):
    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT t.ticket_id, t.customer_id, t.order_id, t.description,
                   t.subcategory, t.sentiment, t.channel, t.priority,
                   t.ticket_status, t.is_escalated,
                   now() < t.created_at + interval '24 hours' AS within_window,
                   (SELECT e.escalation_reason FROM resolveai.escalations e
                    WHERE e.ticket_id = t.ticket_id
                    ORDER BY e.escalation_datetime DESC LIMIT 1) AS reason
            FROM resolveai.support_tickets t
            WHERE t.ticket_status IN ('Open', 'In Progress', 'Waiting on Customer')
            ORDER BY t.created_at DESC
        """)
        tickets = cur.fetchall()

    for ticket, prediction in zip(tickets, ticket_predictions(tickets), strict=False):
        ticket.update(prediction)
        if not ticket.pop("within_window") or ticket["is_escalated"]:
            ticket["escalation_within_24h"] = None
    return tickets


@private.post("/reviewer/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: str, data: TicketInput, reviewer: dict = Depends(require_reviewer)):
    note = data.message.strip()
    if not note:
        raise HTTPException(400, "Enter a resolution first.")

    with get_connection() as conn:
        ticket = conn.execute(
            """
            UPDATE resolveai.support_tickets
            SET ticket_status = 'Resolved', resolution_summary = %s,
                first_response_at = COALESCE(first_response_at, now()),
                resolved_at = now(), assigned_agent_id = %s,
                requires_human_intervention = false
            WHERE ticket_id = %s AND customer_id <> %s
              AND ticket_status IN ('Open', 'In Progress', 'Waiting on Customer')
            RETURNING ticket_id
        """,
            (note, reviewer["sub"], ticket_id, reviewer["sub"]),
        ).fetchone()
        if not ticket:
            raise HTTPException(409, "Ticket unavailable or already resolved.")
        conn.execute(
            """
            UPDATE resolveai.escalations
            SET escalation_status = 'Resolved', resolution_datetime = now(),
                resolution_notes = %s, assigned_specialist_id = %s
            WHERE ticket_id = %s AND escalation_status IN ('Open', 'In Progress')
        """,
            (note, reviewer["sub"], ticket_id),
        )
    return {"status": "Ticket resolved."}


@private.get("/reviewer/pending")
def pending_reviews(reviewer: dict = Depends(require_reviewer)):

    with get_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
                WITH latest AS (
                    SELECT DISTINCT ON (thread_id)
                        thread_id,
                        checkpoint->'channel_values' AS data
                    FROM public.checkpoints
                    WHERE checkpoint_ns = ''
                    AND thread_id LIKE '%:refund:%'
                    ORDER BY thread_id, checkpoint_id DESC
                )
                SELECT
                    split_part(thread_id, ':', 1) AS owner,
                    split_part(thread_id, ':', 3) AS review_id,
                    data->>'order_id' AS order_id,
                    data->>'payment' AS payment,
                    data->>'reason' AS reason
                FROM latest
                WHERE data->>'status' = 'Pending'
            """)

        return cur.fetchall()


app.include_router(private)


@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends()):

    role = authenticate_user(form.username, form.password)
    return {"access_token": create_token(form.username, role), "token_type": "bearer"}


@app.get("/me")
def profile(user: dict = Depends(get_current_user)):
    return {"customer_id": user["sub"], "role": user["role"]}


class RegisterInput(BaseModel):
    full_name: str = Field(pattern=r"\S")
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    phone_number: str = Field(pattern=r"^[0-9]{10}$")
    date_of_birth: PastDate
    city: str = Field(pattern=r"\S")
    state: str = Field(pattern=r"\S")
    pincode: str = Field(pattern=r"^[0-9]{6}$")
    password: str = Field(min_length=12, max_length=128)


@app.post("/register", status_code=201)
def register(data: RegisterInput):

    uid = "CUST" + uuid4().hex
    hashed = password_hash.hash(data.password)

    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO resolveai.customers (
                    customer_id, full_name, email, phone_number,
                    date_of_birth, city, state, pincode, gender,
                    city_tier, registration_date, membership_type,
                    preferred_language, preferred_payment_method,
                    preferred_device, acquisition_channel,
                    account_status, last_login_date,
                    email_verified, phone_verified
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s,
                    'Unspecified', 'Unknown', CURRENT_DATE,
                    'Regular', 'English', 'Unknown', 'Unknown',
                    'Web', 'Active', CURRENT_DATE, false, false
                )
            """,
                (
                    uid,
                    data.full_name,
                    data.email.lower(),
                    data.phone_number,
                    data.date_of_birth,
                    data.city,
                    data.state,
                    data.pincode,
                ),
            )

            conn.execute(
                """
                INSERT INTO resolveai.users
                (customer_id, password_hash, role)
                VALUES (%s, %s, 'customer')
            """,
                (uid, hashed),
            )

    except UniqueViolation:
        raise HTTPException(409, "Email or phone already registered") from None

    return {
        "customer_id": uid,
        "access_token": create_token(uid, "customer"),
        "token_type": "bearer",
    }
