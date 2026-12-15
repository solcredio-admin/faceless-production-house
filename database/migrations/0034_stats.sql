-- Overview graphs: a gauge sample every 5 minutes, pruned to 8 days so the table stays small. Throughput comes from events/publications, which are permanent.
CREATE TABLE IF NOT EXISTS stats_samples (
  at   timestamptz PRIMARY KEY DEFAULT now(),
  data jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS events_entity_action_at ON events (entity, action, at);
