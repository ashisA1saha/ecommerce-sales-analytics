-- Profit and customer-behaviour queries (plain SQL: joins, GROUP BY, HAVING,
-- one derived-table subquery). Paste any block into the Neon SQL editor.
--
-- Definitions
--   revenue  = SUM(quantity * unit_price)            unit_price = price charged at order time
--   profit   = SUM(quantity * (unit_price - cost_price))
--   margin   = 100 * profit / revenue
-- All blocks use Delivered orders unless stated. Change 'Delivered' to see other statuses.
-- Optional date range: add  AND o.order_date BETWEEN '2025-01-01' AND '2025-12-31'  to a WHERE.


-- 1. Profit and margin by category
SELECT cat.category_name,
       SUM(oi.quantity) AS units_sold,
       SUM(oi.quantity * oi.unit_price) AS revenue,
       SUM(oi.quantity * (oi.unit_price - p.cost_price)) AS profit,
       ROUND(100.0 * SUM(oi.quantity * (oi.unit_price - p.cost_price))
             / NULLIF(SUM(oi.quantity * oi.unit_price), 0), 2) AS margin_pct
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p     ON oi.product_id = p.product_id
JOIN categories cat ON p.category_id = cat.category_id
WHERE o.order_status = 'Delivered'
GROUP BY cat.category_name
ORDER BY profit DESC;


-- 2. Profit and margin by product (top 10 by profit)
SELECT p.product_name,
       cat.category_name,
       SUM(oi.quantity) AS units_sold,
       SUM(oi.quantity * oi.unit_price) AS revenue,
       SUM(oi.quantity * (oi.unit_price - p.cost_price)) AS profit,
       ROUND(100.0 * SUM(oi.quantity * (oi.unit_price - p.cost_price))
             / NULLIF(SUM(oi.quantity * oi.unit_price), 0), 2) AS margin_pct
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p     ON oi.product_id = p.product_id
JOIN categories cat ON p.category_id = cat.category_id
WHERE o.order_status = 'Delivered'
GROUP BY p.product_id, p.product_name, cat.category_name
ORDER BY profit DESC
LIMIT 10;


-- 3. Average order value (revenue / orders that have items)
SELECT SUM(oi.quantity * oi.unit_price) AS revenue,
       COUNT(DISTINCT o.order_id) AS orders,
       ROUND(SUM(oi.quantity * oi.unit_price)
             / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS avg_order_value
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status = 'Delivered';


-- 4. Repeat-customer rate
--    customers with 2+ Delivered orders / customers with 1+ Delivered orders
SELECT COUNT(*) AS customers,
       SUM(CASE WHEN t.orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN t.orders >= 2 THEN 1 ELSE 0 END)
             / NULLIF(COUNT(*), 0), 2) AS repeat_rate_pct
FROM (
    SELECT customer_id, COUNT(*) AS orders
    FROM orders
    WHERE order_status = 'Delivered'
      AND customer_id IS NOT NULL
    GROUP BY customer_id
) t;


-- 5. Cancellation rate (cancelled orders / all orders)
SELECT COUNT(*) AS total_orders,
       SUM(CASE WHEN order_status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_orders,
       ROUND(100.0 * SUM(CASE WHEN order_status = 'Cancelled' THEN 1 ELSE 0 END)
             / NULLIF(COUNT(*), 0), 2) AS cancellation_rate_pct
FROM orders;


-- 6. Hand-check for one product: its profit here must equal its row in query 2.
--    Replace 15 with any product_id.
SELECT p.product_name,
       SUM(oi.quantity) AS units_sold,
       SUM(oi.quantity * oi.unit_price) AS revenue,
       SUM(oi.quantity * p.cost_price)  AS cost,
       SUM(oi.quantity * oi.unit_price) - SUM(oi.quantity * p.cost_price) AS profit
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
JOIN products p     ON oi.product_id = p.product_id
WHERE o.order_status = 'Delivered'
  AND p.product_id = 15
GROUP BY p.product_name;
