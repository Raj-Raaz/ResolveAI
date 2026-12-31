SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'resolveai'
ORDER BY table_name;

SELECT pg_size_pretty(
    pg_database_size(current_database())
) AS database_size;


SELECT
    relname AS table_name,
    pg_size_pretty(
        pg_total_relation_size(relid)
    ) AS total_size
FROM pg_stat_user_tables
WHERE schemaname = 'resolveai'
ORDER BY pg_total_relation_size(relid) DESC;


SELECT
    (SELECT COUNT(*) FROM resolveai.customers) AS customers,
    (SELECT COUNT(*) FROM resolveai.products) AS products,
    (SELECT COUNT(*) FROM resolveai.orders) AS orders,
    (SELECT COUNT(*) FROM resolveai.payments) AS payments,
    (SELECT COUNT(*) FROM resolveai.support_tickets) AS tickets,
    (SELECT COUNT(*) FROM resolveai.refunds) AS refunds;

SELECT COUNT(*) AS incorrect_orders
FROM resolveai.orders
WHERE total_amount != (
    subtotal - discount_amount
    + shipping_charge + tax_amount
);

SELECT COUNT(*) AS mismatched_customers
FROM resolveai.support_tickets t
JOIN resolveai.orders o
    ON t.order_id = o.order_id
WHERE t.customer_id != o.customer_id;

