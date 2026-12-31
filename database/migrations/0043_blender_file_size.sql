-- 60 MB was set for stock footage. Blender videos reach the 8 Mbit/s cap: 104 s made 97 MB and failed media QA for that alone.
UPDATE settings SET value = jsonb_set(value, '{qa,max_mb}', '200') WHERE key='render' AND (value->'qa'->>'max_mb')::numeric < 200;
