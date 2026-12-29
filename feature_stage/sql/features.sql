-- ============================================================
-- FEATURE ENGINEERING PIPELINE
-- Predicting purchase propensity in e-commerce sessions
--
-- Input:
--     events.parquet
--     sessions.parquet
--
-- Observation thresholds:
--     3, 5 and 10 events
--
-- Output:
--     One row per eligible session per threshold
-- ============================================================


-- ============================================================
-- 1. STANDARDISE EVENT DATA
-- ============================================================

CREATE TEMP VIEW normalised_events AS

WITH source_rows AS (

    SELECT *
    FROM events

    -- Support synthetic test datasets without a name column

    UNION ALL BY NAME

    SELECT NULL::VARCHAR AS "name"
    WHERE FALSE
)

SELECT
    token,
    "time",
    "type",
    category,
    "action",
    userId,

    -- Standardise interaction values

    CASE
        WHEN LOWER(TRIM(CAST("name" AS VARCHAR)))
            NOT IN ('', 'null', 'none', '-', 'nan')

        THEN LOWER(TRIM(CAST("name" AS VARCHAR)))

        ELSE NULL

    END AS choice,

    -- Remove URL parameters, fragments and trailing slashes

    NULLIF(
        LOWER(
            REGEXP_REPLACE(
                REGEXP_REPLACE(
                    TRIM(url),
                    '[?#].*$',
                    ''
                ),
                '/+$',
                ''
            )
        ),
        ''
    ) AS clean_url

FROM source_rows;


-- ============================================================
-- 2. DETERMINE PREDICTION CUTOFFS
-- ============================================================

CREATE TEMP TABLE cutoffs AS

WITH early AS (

    SELECT
        token,

        -- Retrieve first 11 timestamps to detect boundary ties

        MIN("time", 11) AS times,

        -- Earliest order confirmation page

        MIN("time") FILTER (
            WHERE clean_url LIKE '%/checkout/onepage/success'
        ) AS first_confirmation_time,

        -- Earliest recorded purchase signal

        MIN("time") FILTER (
            WHERE category = 'Purchase'
                AND "action" = 'Order'
        ) AS first_signal_time

    FROM normalised_events

    GROUP BY token
)

SELECT
    token,
    k AS threshold,
    times[k] AS cutoff,

    COALESCE(
        times[k + 1] = times[k],
        FALSE
    ) AS tied,

    first_confirmation_time,
    first_signal_time

FROM early

CROSS JOIN (
    VALUES (3), (5), (10)
) AS t(k)

WHERE LEN(times) >= k;


-- ============================================================
-- 3. DETERMINE SESSION ELIGIBILITY
-- ============================================================

CREATE TEMP TABLE eligibility AS

SELECT
    c.token,
    c.threshold,
    c.cutoff,
    c.tied,

    CASE

        -- Unreliable order attribution

        WHEN s.order_status = 'uncertain'
            OR s.missing_id_signals > 0
            OR s.unresolved_signals > 0

        THEN 'uncertain'


        -- Purchase already occurred before prediction

        WHEN s.first_order_time <= c.cutoff

        THEN 'already_ordered'


        -- Ambiguous observation boundary

        WHEN c.tied

        THEN 'tie_at_boundary'


        -- Potentially incomplete sessions

        WHEN s.session_start < TIMESTAMP '2023-04-02'
            OR s.session_end >= TIMESTAMP '2023-11-30'

        THEN 'dataset_edge'


        -- Sessions crossing training and validation boundaries

        WHEN (
            s.session_start < TIMESTAMP '2023-10-01'
            AND s.session_end >= TIMESTAMP '2023-10-01'
        )

        OR (
            s.session_start < TIMESTAMP '2023-11-01'
            AND s.session_end >= TIMESTAMP '2023-11-01'
        )

        THEN 'split_boundary'


        -- Potential order confirmation leakage

        WHEN c.first_confirmation_time <= c.cutoff

        THEN 'early_confirmation'


        -- Additional purchase leakage protection

        WHEN c.first_signal_time <= c.cutoff

        THEN 'early_purchase_signal'


        ELSE 'eligible'

    END AS reason,


    -- ========================================================
    -- Chronological dataset splitting
    -- ========================================================

    CASE

        WHEN s.session_start < TIMESTAMP '2023-10-01'
        THEN 'train'

        WHEN s.session_start < TIMESTAMP '2023-11-01'
        THEN 'validation'

        ELSE 'test'

    END AS split,


    -- ========================================================
    -- Target variable
    -- ========================================================

    CAST(
        s.first_order_time IS NOT NULL
        AND s.first_order_time > c.cutoff

        AS INTEGER

    ) AS target_purchase

FROM cutoffs c

JOIN sessions s
    USING (token);


-- ============================================================
-- 4. SELECT OBSERVED EVENTS AND CLASSIFY CUSTOMER BEHAVIOUR
-- ============================================================

CREATE TEMP TABLE features AS

WITH observed AS (

    SELECT
        a.token,
        a.threshold,
        a.cutoff,
        a.split,
        a.target_purchase,

        e."time" AS ts,
        e."type" AS kind,
        e.category,
        e."action" AS act,
        e.choice,
        e.clean_url,


        -- Customer identification

        CASE

            WHEN LOWER(TRIM(CAST(e.userId AS VARCHAR)))
                NOT IN ('', 'null', 'none', '-', 'nan')

            THEN 1

            ELSE 0

        END AS known_id,


        -- ====================================================
        -- Distinguish cart and checkout behaviour
        -- ====================================================

        CASE

            WHEN e.clean_url LIKE '%/checkout-cart.html'
                OR e.clean_url LIKE '%/checkout/cart'
                OR e.clean_url LIKE '%/checkout/cart.html'

            THEN 'cart_viewed'


            WHEN e.clean_url LIKE '%/checkout/login'

            THEN 'checkout_login'


            WHEN e.clean_url LIKE '%/checkout'

            THEN 'checkout_started'


            ELSE NULL

        END AS stage

    FROM eligibility a

    JOIN normalised_events e
        ON e.token = a.token

        -- Prevent future information entering predictors

        AND e."time" <= a.cutoff

    WHERE a.reason = 'eligible'

),


-- ============================================================
-- 5. CUSTOMER JOURNEY AND INTERACTION TIMING
-- ============================================================

journey AS (

    SELECT
        *,

        -- Create meaningful event labels

        CASE

            WHEN category = 'Cart'
                AND act = 'miniCart'

            THEN
                CASE
                    WHEN choice IN ('open', 'close')
                    THEN 'mini_cart_' || choice

                    ELSE 'mini_cart'
                END


            WHEN act IS NOT NULL

            THEN COALESCE(category, 'event')
                || '_'
                || act


            WHEN kind = 'checkout'

            THEN COALESCE(stage, 'other_checkout')


            ELSE COALESCE(kind, 'unknown')

        END AS event_label,


        -- First observed timestamp

        MIN(ts) OVER (
            PARTITION BY token, threshold
        ) AS first_ts,


        -- Time between consecutive recorded interactions

        DATE_DIFF(
            'second',

            LAG(ts) OVER (
                PARTITION BY token, threshold
                ORDER BY ts
            ),

            ts

        ) AS gap_seconds

    FROM observed

),


-- ============================================================
-- 6. AGGREGATE SESSION-LEVEL FEATURES
-- ============================================================

summary AS (

    SELECT
        token,
        threshold,
        cutoff,
        split,
        target_purchase,


        -- ====================================================
        -- Audit field
        -- ====================================================

        COUNT(*) AS observed_events,


        -- ====================================================
        -- 6.1 BROWSING BEHAVIOUR
        -- ====================================================

        -- Total product page views

        COUNTIF(
            kind = 'product'
        ) AS product_views,


        -- Total listing page views

        COUNTIF(
            kind = 'listing'
        ) AS listing_views,


        -- Distinct cleaned product URLs

        COUNT(DISTINCT clean_url) FILTER (

            WHERE kind = 'product'

        ) AS unique_product_pages,


        -- Distinct cleaned listing URLs

        COUNT(DISTINCT clean_url) FILTER (

            WHERE kind = 'listing'

        ) AS unique_listing_pages,


        -- Additional views of previously observed product URLs

        COUNT(clean_url) FILTER (

            WHERE kind = 'product'

        )

        -

        COUNT(DISTINCT clean_url) FILTER (

            WHERE kind = 'product'

        ) AS repeat_product_views,


        -- Homepage engagement

        COUNTIF(
            kind = 'homepage'
        ) AS homepage_views,


        -- Account page engagement

        COUNTIF(
            kind = 'account'
        ) AS account_views,


        -- ====================================================
        -- 6.2 PRODUCT ENGAGEMENT
        -- ====================================================

        -- Product thumbnail interactions

        COUNTIF(
            category = 'ProductPage'
            AND act = 'thumbnailClick'
        ) AS thumbnail_clicks,


        -- Product image interactions

        COUNTIF(
            category = 'ProductPage'
            AND act = 'imageClick'
        ) AS image_clicks,


        -- Total size selections

        COUNTIF(
            category = 'ProductPage'
            AND act = 'selectSize'
        ) AS size_selections,


        -- Total colour selections

        COUNTIF(
            category = 'ProductPage'
            AND act = 'selectColor'
        ) AS colour_selections,


        -- Number of distinct sizes selected

        COUNT(DISTINCT choice) FILTER (

            WHERE category = 'ProductPage'
                AND act = 'selectSize'

        ) AS unique_sizes_selected,


        -- Number of distinct colours selected

        COUNT(DISTINCT choice) FILTER (

            WHERE category = 'ProductPage'
                AND act = 'selectColor'

        ) AS unique_colours_selected,


        -- Combined product information interactions
        -- Reviews, product details and garment care information

        COUNTIF(

            category = 'ProductPage'

            AND act = 'clickAccordion'

            AND (

                choice LIKE 'atsauksmes%'

                OR choice IN (
                    'detalas',
                    'detaļas',
                    'mazgašana un apkope',
                    'mazgāšana un apkope'
                )

            )

        ) AS product_information_clicks,


        -- ====================================================
        -- 6.3 CART BEHAVIOUR
        -- ====================================================

        -- Recorded product-added events

        COUNTIF(
            kind = 'product-added'
        ) AS product_added_events,


        -- Mini cart opening interactions

        COUNTIF(
            category = 'Cart'
            AND act = 'miniCart'
            AND choice = 'open'
        ) AS mini_cart_opens,


        -- Mini cart closing interactions

        COUNTIF(
            category = 'Cart'
            AND act = 'miniCart'
            AND choice = 'close'
        ) AS mini_cart_closes,


        -- Whether the customer visited the cart page

        CAST(

            COUNTIF(
                stage = 'cart_viewed'
            ) > 0

            AS INTEGER

        ) AS cart_viewed,


        -- ====================================================
        -- 6.4 CHECKOUT BEHAVIOUR
        -- ====================================================

        -- Whether the checkout login page was visited

        CAST(

            COUNTIF(
                stage = 'checkout_login'
            ) > 0

            AS INTEGER

        ) AS checkout_login,


        -- Whether the checkout page was visited

        CAST(

            COUNTIF(
                stage = 'checkout_started'
            ) > 0

            AS INTEGER

        ) AS checkout_started,


        -- Cart page followed by a later checkout page
        -- Strict ordering avoids assuming sequence within ties

        CAST(

            COALESCE(

                MIN(ts) FILTER (
                    WHERE stage = 'cart_viewed'
                )

                <

                MAX(ts) FILTER (
                    WHERE stage = 'checkout_started'
                ),

                FALSE

            )

            AS INTEGER

        ) AS cart_to_checkout,


        -- ====================================================
        -- 6.5 SEARCH BEHAVIOUR
        -- ====================================================

        COUNTIF(
            category = 'Search'
            AND act = 'Click'
        ) AS search_clicks,


        -- ====================================================
        -- 6.6 CUSTOMER JOURNEY FEATURES
        -- ====================================================

        -- First observed interaction
        -- Handle multiple event labels at the same timestamp

        CASE

            WHEN COUNT(DISTINCT event_label) FILTER (
                WHERE ts = first_ts
            ) > 1

            THEN 'ambiguous'

            ELSE MIN(event_label) FILTER (
                WHERE ts = first_ts
            )

        END AS first_event_type,


        -- Last observed interaction at prediction cutoff

        CASE

            WHEN COUNT(DISTINCT event_label) FILTER (
                WHERE ts = cutoff
            ) > 1

            THEN 'ambiguous'

            ELSE MIN(event_label) FILTER (
                WHERE ts = cutoff
            )

        END AS last_event_type,


        -- ====================================================
        -- 6.7 TEMPORAL FEATURES
        -- ====================================================

        -- Time from first interaction to prediction cutoff

        DATE_DIFF(
            'second',
            MIN(ts),
            cutoff
        ) AS elapsed_seconds,


        -- Longest pause between observed interactions

        COALESCE(
            MAX(gap_seconds),
            0
        ) AS max_event_gap_seconds,


        -- Hour of prediction

        HOUR(cutoff) AS hour_of_day,


        -- Monday = 1, Sunday = 7

        ISODOW(cutoff) AS day_of_week,


        -- Weekend indicator

        CAST(
            ISODOW(cutoff) >= 6
            AS INTEGER
        ) AS is_weekend,


        -- ====================================================
        -- 6.8 CUSTOMER IDENTIFICATION
        -- ====================================================

        -- Retained for auditing and sensitivity analysis
        -- Exclude from initial modelling predictors

        MAX(known_id) AS is_identified


    FROM journey

    GROUP BY
        token,
        threshold,
        cutoff,
        split,
        target_purchase

)


-- ============================================================
-- 7. FINAL FEATURE DATASET
-- ============================================================

SELECT
    *,

    -- Legacy alias for compatibility with existing unit tests
    -- Do not include both columns as model predictors

    product_added_events AS cart_additions

FROM summary;