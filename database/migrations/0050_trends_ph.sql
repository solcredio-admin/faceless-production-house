-- The trend radar also reads the Philippines' daily Google Trends (owner, 2027-01-02).
UPDATE settings SET value = jsonb_set(value, '{google_trends_rss}', (value->'google_trends_rss') || '["https://trends.google.com/trending/rss?geo=PH"]')
WHERE key = 'trends' AND NOT (value->'google_trends_rss') ? 'https://trends.google.com/trending/rss?geo=PH';
