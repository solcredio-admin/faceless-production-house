-- CH05 shared CH03's voice. Give it the owner's preferred female voice so every channel sounds different.
UPDATE channels SET voice_profile = jsonb_set(voice_profile, '{voice}', '"af_heart"')
WHERE id = 'CH05' AND voice_profile->>'voice' = 'am_michael';
