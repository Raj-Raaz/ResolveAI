-- Customer order history
CREATE INDEX IF NOT EXISTS idx_orders_customer
ON resolveai.orders(customer_id);

-- Order dates
CREATE INDEX IF NOT EXISTS idx_orders_datetime
ON resolveai.orders(order_datetime);

-- Order items
CREATE INDEX IF NOT EXISTS idx_items_order
ON resolveai.order_items(order_id);

CREATE INDEX IF NOT EXISTS idx_items_product
ON resolveai.order_items(product_id);

-- Payments
CREATE INDEX IF NOT EXISTS idx_payments_order
ON resolveai.payments(order_id);

-- Shipments
CREATE INDEX IF NOT EXISTS idx_shipments_order
ON resolveai.shipments(order_id);

-- Shipment items
CREATE INDEX IF NOT EXISTS idx_shipment_items_shipment
ON resolveai.shipment_items(shipment_id);

-- Customer tickets
CREATE INDEX IF NOT EXISTS idx_tickets_customer
ON resolveai.support_tickets(customer_id);

CREATE INDEX IF NOT EXISTS idx_tickets_order
ON resolveai.support_tickets(order_id);

-- Ticket creation date
CREATE INDEX IF NOT EXISTS idx_tickets_created
ON resolveai.support_tickets(created_at);

-- Escalations
CREATE INDEX IF NOT EXISTS idx_escalations_ticket
ON resolveai.escalations(ticket_id);

-- Refunds
CREATE INDEX IF NOT EXISTS idx_refunds_order
ON resolveai.refunds(order_id);

-- Human approvals
CREATE INDEX IF NOT EXISTS idx_approvals_ticket
ON resolveai.human_approvals(ticket_id);

-- Feedback
CREATE INDEX IF NOT EXISTS idx_feedback_ticket
ON resolveai.customer_feedback(ticket_id);