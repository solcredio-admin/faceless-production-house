-- 0002: the four channel hypotheses. All start as 'draft'; launching one is a dashboard/approval action.
INSERT INTO channels (id, name, niche, status, strategy) VALUES
  ('CH01', 'Applied AI and technology', 'applied-ai-tech', 'draft', '{"recommendation": "hold"}'),
  ('CH02', 'Business and financial education', 'business-finance', 'draft', '{"recommendation": "third", "rules": ["education only", "no investment advice", "disclaimer required"]}'),
  ('CH03', 'Science and engineering', 'science-engineering', 'draft', '{"recommendation": "launch"}'),
  ('CH04', 'History and documentaries', 'history-documentary', 'draft', '{"recommendation": "launch"}')
ON CONFLICT (id) DO NOTHING;
