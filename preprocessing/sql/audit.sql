SELECT count(*) AS total_events,
       min("time") AS earliest_event,
       max("time") AS latest_event,
       count(*) FILTER (WHERE "time" IS NULL) AS missing_or_invalid_time,
       count(*) FILTER (WHERE "type" IS NULL) AS missing_type,
       count(*) FILTER (WHERE "userId" IS NULL) AS missing_user_id
FROM events;
