CREATE TEMP VIEW clean_events AS
SELECT * REPLACE (
    nullif(trim("type"), '') AS "type",
    try_cast("time" AS TIMESTAMP) AS "time"
)
FROM read_csv(
    getvariable('source_file'),
    delim = ';', header = true, encoding = 'cp1252',
    all_varchar = true, nullstr = ['', 'NULL']
);
