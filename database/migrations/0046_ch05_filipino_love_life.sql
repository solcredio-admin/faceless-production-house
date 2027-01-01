-- CH05 turns to the psychology of Filipino love life (owner, 2027-01-01). Safe to run again.
UPDATE channels SET description = 'The psychology of Filipino love life: crushes, torpe, hugot, situationships, LDR and family approval, explained with real research.',
  strategy = strategy || '{
  "angle": "why Filipinos love, wait and get hurt the way they do (torpe, hugot, situationships, long-distance OFW love, family approval, utang na loob), with the science behind it and a moment every Pinoy viewer recognises from their own love life",
  "wikipedia_categories": ["Love", "Romance", "Intimate relationships", "Dating", "Online dating", "Interpersonal attraction", "Attachment theory", "Filipino values", "Marriage, unions and partnerships in the Philippines", "Family in the Philippines"],
  "rss": ["https://www.sciencedaily.com/rss/mind_brain/relationships.xml",
          "https://news.google.com/rss/search?q=%22love+life%22+Filipinos+OR+Pinoys+when:90d&hl=en-PH&gl=PH&ceid=PH:en",
          "https://news.google.com/rss/search?q=%22Filipino+couples%22+OR+%22Filipino+men%22+OR+%22Filipino+women%22+love+when:90d&hl=en-PH&gl=PH&ceid=PH:en"],
  "rss_max_age_days": 90,
  "youtube_queries": ["hugot love life", "Pinoy relationship advice", "situationship", "torpe"],
  "excluded": ["job", "employer", "hiring", "senate", "election", "president", "murder", "killed", "typhoon", "album", "concert", "eurovision", "disorder", "disease", "cancer", "drug", "bdsm", "penis"]
}'::jsonb
WHERE id = 'CH05';
-- broad Love and Romance categories brought songs and films: dropped, more excluded words
UPDATE channels SET strategy = jsonb_set(jsonb_set(strategy, '{wikipedia_categories}',
  '["Intimate relationships", "Dating", "Online dating", "Interpersonal attraction", "Attachment theory", "Filipino values", "Marriage, unions and partnerships in the Philippines", "Family in the Philippines"]'),
  '{excluded}', '["job", "employer", "hiring", "senate", "election", "president", "murder", "killed", "typhoon", "album", "concert", "eurovision", "disorder", "disease", "cancer", "drug", "bdsm", "penis", "sex", "erotic", "incel", "film", "song", "newsbreak", "american men", "homosexual", "transgender", "cruising"]')
WHERE id = 'CH05';
