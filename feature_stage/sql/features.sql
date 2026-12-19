-- Calendar features use the stored session start time. Monday = 1, Sunday = 7.
SELECT token,
       hour(session_start) AS start_hour,
       isodow(session_start) AS start_iso_weekday
FROM sessions;

CREATE TEMP TABLE cutoffs AS

WITH early AS (
    SELECT
        token,
        MIN("time", 11) AS times
    FROM events
    GROUP BY token
)

SELECT
    token,
    k AS threshold,
    times[k] AS cutoff,
    times[k + 1] = times[k] AS tied

FROM early
CROSS JOIN (VALUES (3), (5), (10)) t(k)

WHERE LEN(times) >= k;

CREATE TEMP TABLE eligibility AS

SELECT
    c.*,

    CASE
        WHEN s.order_status = 'uncertain'
            OR s.missing_id_signals > 0
            OR s.unresolved_signals > 0
        THEN 'uncertain'

        WHEN s.first_order_time <= c.cutoff
        THEN 'already_ordered'

        WHEN c.tied
        THEN 'tie_at_boundary'

        WHEN s.session_start < TIMESTAMP '2023-04-02'
            OR s.session_end >= TIMESTAMP '2023-11-30'
        THEN 'dataset_edge'

        WHEN (
            s.session_start < TIMESTAMP '2023-10-01'
            AND s.session_end >= TIMESTAMP '2023-10-01'
        )
        OR (
            s.session_start < TIMESTAMP '2023-11-01'
            AND s.session_end >= TIMESTAMP '2023-11-01'
        )
        THEN 'split_boundary'

        ELSE 'eligible'

    END AS reason,

    CASE
        WHEN s.session_start < TIMESTAMP '2023-10-01'
        THEN 'train'

        WHEN s.session_start < TIMESTAMP '2023-11-01'
        THEN 'validation'

        ELSE 'test'

    END AS split,

    CAST(
        s.first_order_time IS NOT NULL
        AND s.first_order_time > c.cutoff
        AS INTEGER
    ) AS target_purchase

FROM cutoffs c

JOIN sessions s
    USING (token);


CREATE TEMP TABLE features AS

SELECT
    a.token,
    a.threshold,
    a.cutoff,
    a.split,
    a.target_purchase,

    COUNT(*) AS observed_events,

    -- Browsing behaviour

    COUNT(*) FILTER (WHERE e.type = 'product')
        AS product_views,

    COUNT(*) FILTER (WHERE e.type = 'listing')
        AS listing_views,

    COUNT(
        DISTINCT REGEXP_REPLACE(e.url, '[?#].*$', '')
    ) FILTER (
        WHERE e.type = 'product'
    ) AS unique_product_pages,

    -- Product engagement

    COUNT(*) FILTER (WHERE
        e.category = 'ProductPage'
        AND e.action = 'thumbnailClick'
    ) AS thumbnail_clicks,

    COUNT(*) FILTER (WHERE
        e.category = 'ProductPage'
        AND e.action = 'selectSize'
    ) AS size_selections,

    COUNT(*) FILTER (WHERE
        e.category = 'ProductPage'
        AND e.action = 'selectColor'
    ) AS colour_selections,

    -- Purchase intent

    COUNT(*) FILTER (WHERE e.type = 'product-added')
        AS cart_additions,

    MAX(
        CASE
            WHEN e.type = 'checkout' THEN 1
            ELSE 0
        END
    ) AS checkout_started,

    -- Search behaviour

    COUNT(*) FILTER (WHERE
        e.category = 'Search'
        AND e.action = 'Click'
    ) AS search_clicks,

    -- Time-based features

    DATE_DIFF(
        'second',
        MIN(e.time),
        a.cutoff
    ) AS elapsed_seconds,

    -- Customer identification

    MAX(
        CASE
            WHEN LOWER(TRIM(CAST(e.userId AS VARCHAR)))
                NOT IN ('', 'null', 'none', '-', 'nan')
            THEN 1
            ELSE 0
        END
    ) AS is_identified,

    HOUR(a.cutoff) AS hour_of_day,

    ISODOW(a.cutoff) AS day_of_week

FROM events e

JOIN eligibility a
    ON e.token = a.token
    AND e.time <= a.cutoff

WHERE a.reason = 'eligible'

GROUP BY
    a.token,
    a.threshold,
    a.cutoff,
    a.split,
    a.target_purchase;