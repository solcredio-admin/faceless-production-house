-- 0030: what fills the frame. 'stock' (footage, as before) or 'blender' (3D scenes drawn by the Mac, no footage).
--   UPDATE settings SET value = value || '{"visuals": "blender"}' WHERE key='render';
UPDATE settings SET value = '{"visuals": "stock"}'::jsonb || value WHERE key='render';

-- The owner's style for each channel (2026-12-12).
UPDATE channels SET strategy = strategy || jsonb_build_object('style', s.style)
FROM (VALUES ('CH01','blender-3d'), ('CH02','flat-2d'), ('CH03','stick-figure'), ('CH04','vox-explainer'), ('CH05','vox-explainer')) AS s(id, style)
WHERE channels.id = s.id;
