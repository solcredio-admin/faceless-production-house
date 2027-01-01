-- CH05 (psychology) had no topic sources, so research never ran and it made no videos.
UPDATE channels SET strategy = strategy || '{"wikipedia_categories": ["Cognitive biases", "Social psychology", "Psychological effects", "Psychology experiments", "Memory", "Habits", "Behavioral economics", "Emotions"], "rss": ["https://www.sciencedaily.com/rss/mind_brain/psychology.xml", "https://www.sciencedaily.com/rss/mind_brain.xml"]}'::jsonb
WHERE id = 'CH05' AND NOT (strategy ? 'wikipedia_categories' OR strategy ? 'rss');
