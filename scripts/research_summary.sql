-- Per-channel research summary: measured demand and momentum (Wikipedia pageviews), score spread, top topics.
-- Run: docker compose exec -T db psql -U fphouse -f - < research_summary.sql
\pset footer off
SELECT channel_id AS ch,
       count(*) AS topics,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY (score_breakdown->'components'->'demand'->>'score')::numeric)::numeric, 1) AS median_demand,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY (score_breakdown->'components'->'trend'->>'score')::numeric)::numeric, 1) AS median_trend,
       round(avg(score), 1) AS avg_score,
       max(score) AS best,
       count(*) FILTER (WHERE score >= 70) AS ge70,
       count(*) FILTER (WHERE score >= 55 AND score < 70) AS s55_69
FROM topics GROUP BY channel_id ORDER BY channel_id;

SELECT channel_id AS ch, round(score, 1) AS score, score_breakdown->>'class' AS class, left(title, 70) AS title,
       score_breakdown->'components'->'demand'->>'evidence' AS demand
FROM (SELECT *, row_number() OVER (PARTITION BY channel_id ORDER BY score DESC) rn FROM topics) t
WHERE rn <= 5 ORDER BY channel_id, score DESC;
