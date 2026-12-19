CREATE TEMP TABLE sessions AS
WITH visits AS (
    SELECT token, min("time") AS session_start, max("time") AS session_end,
           count(*) AS event_count
    FROM events GROUP BY token
), evidence AS (
    SELECT s.token, count(*) AS signal_count,
           count(*) FILTER (WHERE s.order_id IS NULL) AS missing_id_signals,
           count(*) FILTER (WHERE o.order_token <> s.token) AS repeat_signals,
           count(*) FILTER (WHERE s.order_id IS NOT NULL AND o.order_token IS NULL) AS unresolved_signals
    FROM signals s LEFT JOIN orders o USING(order_id)
    GROUP BY s.token
), credited AS (
    SELECT order_token AS token, count(*) AS order_count, min(order_time) AS first_order_time
    FROM orders WHERE order_token IS NOT NULL GROUP BY order_token
)
SELECT v.*, coalesce(e.signal_count,0) AS signal_count,
       coalesce(e.missing_id_signals,0) AS missing_id_signals,
       coalesce(e.repeat_signals,0) AS repeat_signals,
       coalesce(e.unresolved_signals,0) AS unresolved_signals,
       coalesce(c.order_count,0) AS order_count, c.first_order_time,
       CASE WHEN c.order_count>0 THEN 'order_observed'
            WHEN e.signal_count>0 THEN 'uncertain'
            ELSE 'no_order_observed' END AS order_status
FROM visits v LEFT JOIN evidence e USING(token) LEFT JOIN credited c USING(token);
