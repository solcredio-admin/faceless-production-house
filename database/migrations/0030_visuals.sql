-- 0030: what fills the frame. 'stock' (footage, as before) or 'blender' (3D scenes drawn by the Mac, no footage).
--   UPDATE settings SET value = value || '{"visuals": "blender"}' WHERE key='render';
UPDATE settings SET value = '{"visuals": "stock"}'::jsonb || value WHERE key='render';
