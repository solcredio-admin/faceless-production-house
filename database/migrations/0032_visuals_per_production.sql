-- 0032: Blender or stock is decided per production (see production.draws_with_blender), so this server renders
-- beside the Mac. render.visuals = 'blender' now means "Blender whenever the Mac can take it, else stock".
ALTER TABLE productions ADD COLUMN IF NOT EXISTS visuals text CHECK (visuals IN ('blender','stock'));
UPDATE productions SET visuals='stock' WHERE id IN (SELECT production_id FROM artifacts WHERE kind LIKE 'scene%\_video');
UPDATE productions SET visuals='blender' WHERE visuals IS NULL AND status IN ('animating','rendering');
