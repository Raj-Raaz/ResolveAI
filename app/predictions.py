from pathlib import Path

import joblib
import pandas as pd
from psycopg.rows import dict_row
from transformers import pipeline

from app.auth import customer_id
from database.connection import get_connection

models = Path(__file__).resolve().parents[1] / "models/machine_learning"
delay = joblib.load(models / "01_delivery_delay_prediction.joblib")
duration = joblib.load(models / "02_delivery_duration_prediction.joblib")
escalation = joblib.load(models / "03_ticket_escalation_prediction.joblib")
priority = joblib.load(models / "04_ticket_priority_prediction.joblib")
resolution = joblib.load(models / "05_resolution_time_prediction.joblib")
dissatisfaction = joblib.load(models / "06_customer_dissatisfaction.joblib")
segmentation = joblib.load(models / "07_customer_segmentation.joblib")
classifier = pipeline(
    "text-classification", model=str(models.parent / "transformers/distilbert_intent"), device=-1
)


def delivery_forecast(order_id, connection=get_connection):
    query = """
        SELECT shipping_state, delivery_type,
               ln(1 + total_amount)::float AS log_amount,
               shipping_charge::float,
               sum(quantity) AS total_units,
               count(DISTINCT seller_id) AS seller_count,
               estimated_delivery_date - approved::date AS promised_days,
               extract(hour FROM approved)::int AS approval_hour,
               extract(isodow FROM approved) >= 6 AS is_weekend
        FROM (
            SELECT *,
                   approval_datetime AT TIME ZONE 'Asia/Kolkata' AS approved
            FROM resolveai.orders
            WHERE order_id = %s AND customer_id = %s
        ) o
        JOIN resolveai.order_items USING (order_id)
        WHERE estimated_delivery_date >= approved::date
        GROUP BY shipping_state, delivery_type, total_amount,
                 shipping_charge, estimated_delivery_date, approved
    """
    with connection() as db, db.cursor(row_factory=dict_row) as cur:
        cur.execute(query, (order_id, customer_id.get()))
        rows = cur.fetchall()

    if not rows:
        return None

    X = pd.DataFrame(rows)

    return {
        "delay_predicted": bool(delay.predict(X)[0]),
        "delivery_hours": round(float(duration.predict(X)[0]), 1),
    }


def resolution_hours(rows):
    return round(float(resolution.predict(pd.DataFrame(rows))[0]), 1)


def ticket_predictions(rows):
    if not rows:
        return []
    X = pd.DataFrame(rows, columns=["subcategory", "sentiment", "channel", "priority"])
    priorities = priority.predict(X.drop(columns="priority"))
    risks = escalation.predict(X)
    return [
        {"predicted_priority": str(level), "escalation_within_24h": bool(risk)}
        for level, risk in zip(priorities, risks, strict=False)
    ]


def ticket_forecast(rows):
    return {**ticket_predictions(rows)[0], "resolution_hours": resolution_hours(rows)}


def customer_segment(cur, owner):
    cur.execute(
        """
        SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date -
               MAX((order_datetime AT TIME ZONE 'Asia/Kolkata')::date) AS recency_days,
               COUNT(*) AS frequency, SUM(total_amount)::float AS spend
        FROM resolveai.orders
        WHERE customer_id = %s AND order_status = 'Delivered' AND order_datetime <= now()
        GROUP BY customer_id
    """,
        (owner,),
    )
    row = cur.fetchone()
    if not row:
        return None
    return int(segmentation.predict(pd.DataFrame([row]))[0])


def ticket_dissatisfaction(cur, owner, ticket_id=None):
    cur.execute(
        """
        SELECT ticket_id,
               EXTRACT(EPOCH FROM (resolved_at - created_at)) / 3600 AS resolution_hours,
               EXTRACT(EPOCH FROM (first_response_at - created_at)) / 60 AS response_minutes,
               reopened_count, is_escalated
        FROM resolveai.support_tickets
        WHERE customer_id = %s AND first_response_at <= resolved_at
          AND (%s::text IS NULL OR ticket_id = %s)
        ORDER BY resolved_at DESC, ticket_id DESC LIMIT 1
    """,
        (owner, ticket_id, ticket_id),
    )
    row = cur.fetchone()
    if not row:
        return None
    ticket = row.pop("ticket_id")
    return {
        "ticket_id": ticket,
        "dissatisfied": bool(dissatisfaction.predict(pd.DataFrame([row]))[0]),
    }
