-- Events per ET hour (timestamp_rec is ns since epoch).
SELECT date_trunc('hour', to_timestamp(timestamp_rec / 1e9)) AS hour_et, count(*) AS n
FROM event_table GROUP BY 1 ORDER BY 1;
