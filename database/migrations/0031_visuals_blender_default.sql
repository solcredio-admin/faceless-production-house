-- 0031: the main pipeline draws every scene in Blender; no stock footage is searched or stored.
--   Revert with: UPDATE settings SET value = value || '{"visuals": "stock"}' WHERE key='render';
UPDATE settings SET value = value || '{"visuals": "blender"}' WHERE key='render';
