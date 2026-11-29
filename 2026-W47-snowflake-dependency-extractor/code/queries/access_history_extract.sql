-- Snowflake dependency extractor — Mapper W1 (2026-W47)
--
-- Run this in a worksheet (ACCOUNTADMIN, or a role with IMPORTED PRIVILEGES
-- on the SNOWFLAKE database). ACCESS_HISTORY needs Enterprise Edition or
-- higher, and the view lags up to 3 hours — the newest rows are never "now".
--
-- extract.py reads this file for live mode. In a worksheet, replace
-- %(window_days)s with a plain number (for example 7) in both statements.
--
-- Statement 1: the ACCESS_HISTORY rows the extractor turns into edges.
-- Statement 2: the QUERY_HISTORY count over the same window, for parity
-- check 1 (queries that never touch a column don't appear in statement 1).

SELECT
    ah.query_id,
    ah.query_start_time,
    ah.user_name,
    ah.direct_objects_accessed,
    ah.base_objects_accessed,
    ah.objects_modified,
    ah.object_modified_by_ddl,
    ah.parent_query_id,
    ah.root_query_id,
    qh.query_text
FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY ah
LEFT JOIN SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY qh
    ON ah.query_id = qh.query_id
WHERE ah.query_start_time >= DATEADD(day, -%(window_days)s, CURRENT_TIMESTAMP())
ORDER BY ah.query_start_time;

-- QUERY_HISTORY COUNT --
SELECT COUNT(*)
FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
WHERE start_time >= DATEADD(day, -%(window_days)s, CURRENT_TIMESTAMP());
