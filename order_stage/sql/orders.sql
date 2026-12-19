-- Retain missing references for session auditing, never treat them as one order.
CREATE TEMP TABLE signals AS
SELECT token, "time" AS observed_at, userId,
       CASE WHEN lower(trim(cast("name" AS VARCHAR))) NOT IN
            ('', '-', 'null', 'none', 'nan')
            THEN trim(cast("name" AS VARCHAR)) END AS order_id
FROM events WHERE category='Purchase' AND "action"='Order';

CREATE TEMP TABLE orders AS
WITH hits AS (
    SELECT *, min(observed_at) OVER (PARTITION BY order_id) AS first_seen
    FROM signals WHERE order_id IS NOT NULL
), stats AS (
    SELECT order_id, min(observed_at) AS order_time,
           count(*) AS signal_count, count(DISTINCT token) AS session_count,
           count(DISTINCT userId) AS observed_user_ids,
           count(DISTINCT token) FILTER (WHERE observed_at=first_seen) AS first_tokens,
           min(token) FILTER (WHERE observed_at=first_seen) AS candidate
    FROM hits GROUP BY order_id
)
SELECT * EXCLUDE(candidate),
       CASE WHEN first_tokens=1 AND observed_user_ids<=1 THEN candidate END AS order_token
FROM stats;
