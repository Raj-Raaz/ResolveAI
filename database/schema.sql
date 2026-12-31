CREATE SCHEMA IF NOT EXISTS resolveai;

SET search_path TO resolveai, public;

SET TIME ZONE 'Asia/Kolkata';






CREATE TABLE resolveai.customers (
    customer_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    phone_number TEXT UNIQUE NOT NULL,
    date_of_birth DATE NOT NULL,
    gender TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    pincode VARCHAR(6) NOT NULL,
    city_tier TEXT NOT NULL,
    registration_date DATE NOT NULL,
    membership_type TEXT NOT NULL,
    preferred_language TEXT NOT NULL,
    preferred_payment_method TEXT NOT NULL,
    preferred_device TEXT NOT NULL,
    acquisition_channel TEXT NOT NULL,
    account_status TEXT NOT NULL,
    last_login_date DATE NOT NULL,
    email_verified BOOLEAN NOT NULL,
    phone_verified BOOLEAN NOT NULL,

    CHECK (last_login_date >= registration_date),
    CHECK (date_of_birth < registration_date),
    CHECK (pincode ~ '^[0-9]{6}$')
);








CREATE TABLE IF NOT EXISTS resolveai.users (
    customer_id TEXT PRIMARY KEY REFERENCES resolveai.customers(customer_id),
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'reviewer'))
);

CREATE TABLE resolveai.products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    brand TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    sku TEXT UNIQUE NOT NULL,
    product_description TEXT NOT NULL,
    specifications JSONB NOT NULL,
    mrp NUMERIC(14,2) NOT NULL,
    discount_percentage NUMERIC(5,2) NOT NULL,
    selling_price NUMERIC(14,2) NOT NULL,
    cost_price NUMERIC(14,2) NOT NULL,
    weight_kg NUMERIC(10,3) NOT NULL,
    length_cm NUMERIC(10,2) NOT NULL,
    width_cm NUMERIC(10,2) NOT NULL,
    height_cm NUMERIC(10,2) NOT NULL,
    color TEXT,
    size TEXT,
    material TEXT,
    warranty_months INTEGER NOT NULL,
    returnable BOOLEAN NOT NULL,
    return_window_days INTEGER NOT NULL,
    replacement_available BOOLEAN NOT NULL,
    replacement_window_days INTEGER NOT NULL,
    is_fragile BOOLEAN NOT NULL,
    is_perishable BOOLEAN NOT NULL,
    requires_special_handling BOOLEAN NOT NULL,
    shipping_class TEXT NOT NULL,
    listing_date DATE NOT NULL,
    product_status TEXT NOT NULL,

    CHECK (mrp > 0),
    CHECK (selling_price > 0 AND selling_price <= mrp),
    CHECK (cost_price > 0),
    CHECK (discount_percentage BETWEEN 0 AND 100),
    CHECK (weight_kg > 0),
    CHECK (warranty_months >= 0),
    CHECK (return_window_days >= 0),
    CHECK (replacement_window_days >= 0)
);


CREATE TABLE resolveai.sellers (
    seller_id TEXT PRIMARY KEY,
    seller_name TEXT NOT NULL,
    business_name TEXT NOT NULL,
    business_type TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    phone_number TEXT UNIQUE NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    pincode VARCHAR(6) NOT NULL,
    registration_date DATE NOT NULL,
    primary_category TEXT NOT NULL,
    seller_tier TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    warehouse_city TEXT NOT NULL,
    warehouse_state TEXT NOT NULL,
    warehouse_pincode VARCHAR(6) NOT NULL,
    average_processing_hours NUMERIC(10,2) NOT NULL,
    seller_status TEXT NOT NULL,
    commission_percentage NUMERIC(5,2) NOT NULL,

    CHECK (average_processing_hours >= 0),
    CHECK (commission_percentage BETWEEN 0 AND 100)
);



CREATE TABLE resolveai.seller_products (
    seller_product_id TEXT PRIMARY KEY,
    seller_id TEXT NOT NULL
        REFERENCES resolveai.sellers(seller_id),
    product_id TEXT NOT NULL
        REFERENCES resolveai.products(product_id),
    seller_sku TEXT UNIQUE NOT NULL,
    seller_price NUMERIC(14,2) NOT NULL,
    procurement_cost NUMERIC(14,2) NOT NULL,
    stock_quantity INTEGER NOT NULL,
    reserved_quantity INTEGER NOT NULL,
    reorder_level INTEGER NOT NULL,
    listing_date DATE NOT NULL,
    handling_time_hours NUMERIC(10,2) NOT NULL,
    warehouse_location TEXT NOT NULL,
    listing_status TEXT NOT NULL,
    last_updated_at TIMESTAMPTZ NOT NULL,

    UNIQUE (seller_id, product_id),
    UNIQUE (seller_product_id, seller_id, product_id),

    CHECK (stock_quantity >= 0),
    CHECK (reserved_quantity BETWEEN 0 AND stock_quantity),
    CHECK (seller_price > 0),
    CHECK (procurement_cost > 0)
);



CREATE TABLE resolveai.orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL
        REFERENCES resolveai.customers(customer_id),
    order_datetime TIMESTAMPTZ NOT NULL,
    approval_datetime TIMESTAMPTZ,
    order_status TEXT NOT NULL,
    shipping_address TEXT NOT NULL,
    shipping_city TEXT NOT NULL,
    shipping_state TEXT NOT NULL,
    shipping_pincode VARCHAR(6) NOT NULL,
    billing_city TEXT NOT NULL,
    billing_state TEXT NOT NULL,
    subtotal NUMERIC(14,2) NOT NULL,
    discount_amount NUMERIC(14,2) NOT NULL,
    shipping_charge NUMERIC(14,2) NOT NULL,
    tax_amount NUMERIC(14,2) NOT NULL,
    total_amount NUMERIC(14,2) NOT NULL,
    coupon_code TEXT,
    payment_method TEXT NOT NULL,
    delivery_type TEXT NOT NULL,
    estimated_delivery_date DATE NOT NULL,
    cancellation_datetime TIMESTAMPTZ,
    cancellation_reason TEXT,
    order_source TEXT NOT NULL,

    CHECK (subtotal >= 0),
    CHECK (total_amount >= 0),
    CHECK (discount_amount >= 0),
    CHECK (approval_datetime >= order_datetime),
    CHECK (cancellation_datetime >= order_datetime)
);


CREATE TABLE resolveai.order_items (
    order_item_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL
        REFERENCES resolveai.orders(order_id),
    seller_product_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    seller_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price NUMERIC(14,2) NOT NULL,
    unit_cost NUMERIC(14,2) NOT NULL,
    discount_amount NUMERIC(14,2) NOT NULL,
    tax_percentage NUMERIC(5,2) NOT NULL,
    tax_amount NUMERIC(14,2) NOT NULL,
    item_total NUMERIC(14,2) NOT NULL,
    item_status TEXT NOT NULL,
    return_eligible BOOLEAN NOT NULL,
    replacement_eligible BOOLEAN NOT NULL,
    warranty_months INTEGER NOT NULL,

    FOREIGN KEY (seller_product_id, seller_id, product_id)
        REFERENCES resolveai.seller_products
        (seller_product_id, seller_id, product_id),

    CHECK (quantity > 0),
    CHECK (unit_price > 0),
    CHECK (item_total >= 0)
);

CREATE TABLE resolveai.payments (
    payment_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL
        REFERENCES resolveai.orders(order_id),
    customer_id TEXT NOT NULL
        REFERENCES resolveai.customers(customer_id),
    transaction_reference TEXT UNIQUE NOT NULL,
    payment_method TEXT NOT NULL,
    payment_gateway TEXT NOT NULL,
    payment_datetime TIMESTAMPTZ NOT NULL,
    payment_amount NUMERIC(14,2) NOT NULL,
    payment_status TEXT NOT NULL,
    payment_attempt INTEGER NOT NULL,
    currency VARCHAR(3) NOT NULL,
    failure_reason TEXT,
    is_duplicate_payment BOOLEAN NOT NULL,
    settlement_status TEXT NOT NULL,
    settlement_datetime TIMESTAMPTZ,

    CHECK (payment_amount >= 0),
    CHECK (payment_attempt > 0)
);


CREATE TABLE resolveai.shipments (
    shipment_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL
        REFERENCES resolveai.orders(order_id),
    seller_id TEXT NOT NULL
        REFERENCES resolveai.sellers(seller_id),
    tracking_number TEXT UNIQUE NOT NULL,
    logistics_partner TEXT NOT NULL,
    origin_city TEXT NOT NULL,
    origin_state TEXT NOT NULL,
    origin_pincode VARCHAR(6) NOT NULL,
    destination_city TEXT NOT NULL,
    destination_state TEXT NOT NULL,
    destination_pincode VARCHAR(6) NOT NULL,
    estimated_distance_km NUMERIC(12,2) NOT NULL,
    shipping_class TEXT NOT NULL,
    package_weight_kg NUMERIC(10,3) NOT NULL,
    dispatch_datetime TIMESTAMPTZ NOT NULL,
    estimated_delivery_datetime TIMESTAMPTZ NOT NULL,
    actual_delivery_datetime TIMESTAMPTZ,
    shipment_status TEXT NOT NULL,
    delivery_attempts INTEGER NOT NULL,
    delay_reason TEXT,
    damage_reported BOOLEAN NOT NULL,
    lost_package BOOLEAN NOT NULL,
    shipping_cost NUMERIC(14,2) NOT NULL,
    last_tracking_update TIMESTAMPTZ NOT NULL,

    CHECK (package_weight_kg > 0),
    CHECK (delivery_attempts >= 0),
    CHECK (actual_delivery_datetime >= dispatch_datetime)
);

CREATE TABLE resolveai.shipment_items (
    shipment_item_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL
        REFERENCES resolveai.shipments(shipment_id),
    order_item_id TEXT NOT NULL
        REFERENCES resolveai.order_items(order_item_id),
    quantity_shipped INTEGER NOT NULL,

    CHECK (quantity_shipped > 0)
);

CREATE TABLE resolveai.support_tickets (
    ticket_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL
        REFERENCES resolveai.customers(customer_id),
    order_id TEXT REFERENCES resolveai.orders(order_id),
    order_item_id TEXT REFERENCES resolveai.order_items(order_item_id),
    payment_id TEXT REFERENCES resolveai.payments(payment_id),
    shipment_id TEXT REFERENCES resolveai.shipments(shipment_id),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    intent TEXT NOT NULL,
    sentiment TEXT NOT NULL,
    emotion TEXT NOT NULL,
    urgency TEXT NOT NULL,
    priority TEXT NOT NULL,
    channel TEXT NOT NULL,
    ticket_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    first_response_at TIMESTAMPTZ,
    resolved_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    assigned_department TEXT NOT NULL,
    assigned_agent_id TEXT NOT NULL,
    sla_deadline TIMESTAMPTZ NOT NULL,
    resolution_type TEXT,
    resolution_summary TEXT,
    reopened_count INTEGER NOT NULL,
    is_escalated BOOLEAN NOT NULL,
    requires_human_intervention BOOLEAN NOT NULL,

    CHECK (reopened_count >= 0),
    CHECK (first_response_at >= created_at),
    CHECK (resolved_at >= created_at),
    CHECK (closed_at >= created_at)
);

CREATE TABLE resolveai.conversations (
    message_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL
        REFERENCES resolveai.support_tickets(ticket_id),
    sender_type TEXT NOT NULL,
    sender_id TEXT NOT NULL,
    message_sequence INTEGER NOT NULL,
    message_text TEXT NOT NULL,
    message_datetime TIMESTAMPTZ NOT NULL,
    message_type TEXT NOT NULL,
    sentiment TEXT NOT NULL,
    emotion TEXT NOT NULL,
    language TEXT NOT NULL,
    contains_attachment BOOLEAN NOT NULL,
    attachment_type TEXT,
    is_internal_note BOOLEAN NOT NULL,
    requires_response BOOLEAN NOT NULL,

    UNIQUE (ticket_id, message_sequence),
    CHECK (message_sequence > 0)
);

CREATE TABLE resolveai.escalations (
    escalation_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL
        REFERENCES resolveai.support_tickets(ticket_id),
    escalation_level INTEGER NOT NULL,
    escalated_from TEXT NOT NULL,
    escalated_to TEXT NOT NULL,
    escalation_reason TEXT NOT NULL,
    escalation_datetime TIMESTAMPTZ NOT NULL,
    escalation_type TEXT NOT NULL,
    previous_priority TEXT NOT NULL,
    updated_priority TEXT NOT NULL,
    assigned_specialist_id TEXT NOT NULL,
    escalation_status TEXT NOT NULL,
    resolution_datetime TIMESTAMPTZ,
    resolution_notes TEXT,

    CHECK (escalation_level > 0),
    CHECK (resolution_datetime >= escalation_datetime)
);

CREATE TABLE resolveai.human_approvals (
    approval_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL
        REFERENCES resolveai.support_tickets(ticket_id),
    action_type TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    requested_at TIMESTAMPTZ NOT NULL,
    proposed_action JSONB NOT NULL,
    proposed_amount NUMERIC(14,2),
    supporting_evidence JSONB NOT NULL,
    policy_reference TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    approval_status TEXT NOT NULL,
    reviewer_id TEXT,
    reviewed_at TIMESTAMPTZ,
    reviewer_comments TEXT,
    modified_action JSONB,
    approved_amount NUMERIC(14,2),
    execution_status TEXT NOT NULL,
    executed_at TIMESTAMPTZ,
    workflow_id TEXT NOT NULL,

    CHECK (proposed_amount >= 0),
    CHECK (approved_amount >= 0),
    CHECK (reviewed_at >= requested_at),
    CHECK (executed_at >= requested_at)
);

CREATE TABLE resolveai.refunds (
    refund_id TEXT PRIMARY KEY,
    ticket_id TEXT REFERENCES resolveai.support_tickets(ticket_id),
    order_id TEXT NOT NULL REFERENCES resolveai.orders(order_id),
    order_item_id TEXT REFERENCES resolveai.order_items(order_item_id),
    payment_id TEXT NOT NULL REFERENCES resolveai.payments(payment_id),
    customer_id TEXT NOT NULL REFERENCES resolveai.customers(customer_id),
    refund_reason TEXT NOT NULL,
    refund_type TEXT NOT NULL,
    requested_amount NUMERIC(14,2) NOT NULL,
    approved_amount NUMERIC(14,2),
    refund_method TEXT NOT NULL,
    request_datetime TIMESTAMPTZ NOT NULL,
    approval_datetime TIMESTAMPTZ,
    processed_datetime TIMESTAMPTZ,
    completed_datetime TIMESTAMPTZ,
    refund_status TEXT NOT NULL,
    rejection_reason TEXT,
    requires_approval BOOLEAN NOT NULL,
    approval_id TEXT REFERENCES resolveai.human_approvals(approval_id),
    refund_reference TEXT NOT NULL,

    CHECK (requested_amount >= 0),
    CHECK (approved_amount >= 0),
    CHECK (completed_datetime >= request_datetime)
);

CREATE TABLE resolveai.customer_feedback (
    feedback_id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL
        REFERENCES resolveai.support_tickets(ticket_id),
    customer_id TEXT NOT NULL
        REFERENCES resolveai.customers(customer_id),
    order_id TEXT REFERENCES resolveai.orders(order_id),
    feedback_datetime TIMESTAMPTZ NOT NULL,
    csat_score INTEGER NOT NULL,
    nps_score INTEGER NOT NULL,
    customer_effort_score INTEGER NOT NULL,
    resolution_satisfaction INTEGER NOT NULL,
    agent_rating INTEGER NOT NULL,
    feedback_text TEXT NOT NULL,
    feedback_sentiment TEXT NOT NULL,
    issue_resolved BOOLEAN NOT NULL,
    would_recommend BOOLEAN NOT NULL,
    response_channel TEXT NOT NULL,

    CHECK (csat_score BETWEEN 1 AND 5),
    CHECK (nps_score BETWEEN 0 AND 10),
    CHECK (customer_effort_score BETWEEN 1 AND 7),
    CHECK (agent_rating BETWEEN 1 AND 5)
);


