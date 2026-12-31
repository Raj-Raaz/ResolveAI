from psycopg.rows import dict_row

from app.auth import customer_id
from database.connection import get_connection


def get_order_context(order_id, sections=None, connection=get_connection):
    """Fetch only the requested sections, or the full context for existing callers."""
    if sections is None:
        sections = {"summary", "products", "delivery", "billing", "refunds", "tickets"}
    if "returns" in sections:
        sections = sections | {"products", "delivery"}

    uid = customer_id.get()

    with connection() as db, db.transaction(), db.cursor(row_factory=dict_row) as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SET LOCAL TIME ZONE 'Asia/Kolkata'")
        cur.execute(
            """
            SELECT order_id, order_status, total_amount
            FROM resolveai.orders
            WHERE order_id = %s AND customer_id = %s
        """,
            (order_id, uid),
        )

        order = cur.fetchone()

        if not order:
            return None

        def rows(sql):
            cur.execute(sql, (order_id,))
            return cur.fetchall()

        cancelled = order["order_status"] == "Cancelled"
        if cancelled or "summary" in sections or "delivery" in sections:
            order.update(
                rows("""
                SELECT order_datetime, estimated_delivery_date, cancellation_reason
                FROM resolveai.orders WHERE order_id = %s
            """)[0]
            )
            if cancelled:
                order.pop("estimated_delivery_date")
                order["return_available"] = order["replacement_available"] = False
            elif order["order_status"] == "Delivered":
                order.pop("estimated_delivery_date")
                sections = sections | {"delivery"}

        if "returns" in sections:
            cur.execute(
                """
                SELECT DISTINCT ON (order_item_id) order_item_id, ticket_status, resolution_summary
                FROM resolveai.support_tickets
                WHERE order_id = %s AND customer_id = %s AND category = 'Return'
                ORDER BY order_item_id, created_at DESC
            """,
                (order_id, uid),
            )
            order["return_requests"] = cur.fetchall()

        if "products" in sections:
            order["items"] = rows("""
                SELECT i.order_item_id, p.product_name,
                       i.quantity, i.item_total,
                       i.return_eligible, p.returnable,
                       p.return_window_days, i.replacement_eligible,
                       p.replacement_available,
                       p.replacement_window_days, i.warranty_months
                FROM resolveai.order_items i
                JOIN resolveai.products p USING (product_id)
                WHERE i.order_id = %s
            """)
            if cancelled:
                for item in order["items"]:
                    item.update(return_eligible=False, replacement_eligible=False)

        if "delivery" in sections:
            order["shipments"] = rows("""
                SELECT s.shipment_id, s.shipment_status,
                       s.logistics_partner, s.tracking_number,
                       CASE WHEN s.actual_delivery_datetime IS NULL
                            THEN s.estimated_delivery_datetime END AS estimated_delivery_datetime,
                       s.actual_delivery_datetime, s.delay_reason,
                       si.order_item_id, si.quantity_shipped
                FROM resolveai.shipments s
                LEFT JOIN resolveai.shipment_items si USING (shipment_id)
                WHERE s.order_id = %s
            """)

        if "billing" in sections:
            order.update(
                rows("""
                SELECT subtotal, discount_amount, shipping_charge, tax_amount,
                       payment_method
                FROM resolveai.orders WHERE order_id = %s
            """)[0]
            )
            order["payments"] = rows("""
                SELECT payment_id, payment_method, payment_amount,
                       payment_status, currency, failure_reason,
                       settlement_status, is_duplicate_payment
                FROM resolveai.payments
                WHERE order_id = %s
            """)
            if cancelled:
                for payment in order["payments"]:
                    if (
                        payment["payment_method"] == "Cash on Delivery"
                        and payment["payment_status"] == "Pending"
                    ):
                        payment["payment_status"] = "No payment due"

        if "refunds" in sections:
            order["refunds"] = rows("""
                SELECT refund_id, refund_status, approved_amount,
                       refund_method, completed_datetime, rejection_reason
                FROM resolveai.refunds
                WHERE order_id = %s
            """)
            cur.execute(
                """
                SELECT checkpoint->'channel_values'->>'status' AS status
                FROM public.checkpoints
                WHERE split_part(thread_id, ':', 1) = %s
                  AND split_part(thread_id, ':', 2) = 'refund'
                  AND checkpoint_ns = ''
                  AND checkpoint->'channel_values'->>'order_id' = %s
                  AND checkpoint->'channel_values'->>'status' IS NOT NULL
                ORDER BY checkpoint_id DESC LIMIT 1
            """,
                (uid, order_id),
            )

            order["simulated_review"] = cur.fetchone()

        if "tickets" in sections:
            order["tickets"] = rows("""
                SELECT ticket_id, subject, ticket_status,
                       is_escalated, resolution_summary
                FROM resolveai.support_tickets
                WHERE order_id = %s
                ORDER BY created_at DESC LIMIT 5
            """)

        return order
