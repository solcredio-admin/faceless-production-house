-- Enable automatic review for the existing awaiting-review queue; admins can still turn it off.
UPDATE settings
SET value = jsonb_set(value, '{enabled}', 'true'::jsonb, true),
    updated_at = now()
WHERE key = 'review_bot';
