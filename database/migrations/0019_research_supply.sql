-- 0019: Phase 3 refinement. Topic supply ran dry for 3 of 4 channels (random long-tail sampling, tiny categories).
CREATE TABLE IF NOT EXISTS wiki_category_cache (       -- category membership changes slowly; refetch weekly
  category   text PRIMARY KEY,
  pages      jsonb NOT NULL,
  subcats    jsonb NOT NULL,
  fetched_at timestamptz NOT NULL DEFAULT now()
);

UPDATE settings SET value = value || '{"candidate_pool_per_run": 600, "subcategory_depth": 1, "max_subcats_per_seed": 10}' WHERE key='topic_scoring';

-- Broader evergreen seeds (one subcategory level is added automatically; missing categories are simply empty).
UPDATE channels SET strategy = jsonb_set(strategy, '{wikipedia_categories}', CASE id
  WHEN 'CH01' THEN '["Applications of artificial intelligence","Computer security exploits","Automation","Machine learning","Robotics","History of computing","Cryptography","Malware"]'::jsonb
  WHEN 'CH02' THEN '["Business models","Economic bubbles","Corporate scandals","Financial crises","Ponzi schemes","Stock market crashes","Monopoly (economics)","Marketing techniques"]'::jsonb
  WHEN 'CH03' THEN '["Engineering failures","Megaprojects","Unsolved problems in physics","Space telescopes","Space probes","Inventions","Spacecraft","Nuclear accidents","Volcanoes"]'::jsonb
  ELSE '["Ancient Greek technology","Ancient Roman technology","Undeciphered writing systems","Archaeological sites","Shipwrecks","History of science","Ancient Egyptian technology","Medieval technology","Lost cities and towns"]'::jsonb END);
