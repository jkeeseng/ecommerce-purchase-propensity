-- Collapse only rows identical across all columns, including null positions.
-- Repeated actions with different timestamps or other fields remain separate.
-- Identify page-view records eligible for deduplication

CREATE TEMP VIEW tagged AS

SELECT
    *,

    (
        type IN (
            'listing',
            'product',
            'homepage',
            'account',
            'checkout',
            'other'
        )

        AND category IS NULL
        AND action IS NULL

    ) IS TRUE AS is_page

FROM events;


-- Remove exact duplicate page views
-- Preserve all other behavioural events

CREATE TEMP VIEW cleaned AS

SELECT DISTINCT * EXCLUDE (is_page)

FROM tagged

WHERE is_page

UNION ALL

SELECT * EXCLUDE (is_page)

FROM tagged

WHERE NOT is_page;