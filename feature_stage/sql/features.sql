-- RANGE includes every event at the current timestamp. A tie across a
-- cutoff skips that count, so no arbitrary ordering can change the features.
WITH history AS (
    SELECT token, "time" AS cutoff_time,
           count(*) OVER w AS event_number,
           count(*) FILTER (WHERE "type" = 'product-added') OVER w AS cart_additions,
           max(CASE WHEN nullif(trim(userId), '') IS NOT NULL THEN 1 ELSE 0 END)
               OVER w AS is_identified
    FROM events
    WHERE "time" IS NOT NULL
    WINDOW w AS (PARTITION BY token ORDER BY "time"
                 RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
), cutoffs AS (
    SELECT DISTINCT * FROM history WHERE event_number IN (3, 5, 10)
)
SELECT c.*, hour(s.session_start) AS start_hour,
       isodow(s.session_start) AS start_iso_weekday,
       CASE WHEN s.first_order_time > c.cutoff_time THEN 1 ELSE 0 END AS target_purchase
FROM cutoffs c JOIN sessions s USING (token)
WHERE s.missing_id_signals = 0 AND s.unresolved_signals = 0
  AND ((s.order_status = 'no_order_observed' AND s.first_order_time IS NULL)
    OR (s.order_status = 'order_observed' AND s.first_order_time > c.cutoff_time))
