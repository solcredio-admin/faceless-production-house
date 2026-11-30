-- 0001: initial schema (from database/schemas/proposal-v1.sql, approved 2026-11-28).
-- Applied by the worker at startup; tracked in schema_migrations.

CREATE TABLE channels (
  id              text PRIMARY KEY,                 -- 'CH01'
  name            text NOT NULL,
  niche           text NOT NULL,
  status          text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','active','paused','retired')),
  audience        text,
  strategy        jsonb NOT NULL DEFAULT '{}',      -- keywords, excluded subjects, formats, templates
  voice_profile   jsonb NOT NULL DEFAULT '{}',      -- tts engine, voice id, speed
  daily_quota     int  NOT NULL DEFAULT 5 CHECK (daily_quota BETWEEN 1 AND 5),
  monthly_budget_usd numeric(10,2) NOT NULL DEFAULT 0,
  pause_reason    text,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE platform_accounts (                    -- one row per channel per platform; tokens live in a secret store, not here
  id              bigserial PRIMARY KEY,
  channel_id      text NOT NULL REFERENCES channels(id),
  platform        text NOT NULL CHECK (platform IN ('youtube','tiktok','instagram','facebook')),
  external_id     text,                             -- YouTube channel id etc.
  credential_ref  text NOT NULL,                    -- name of the n8n credential / secret
  enabled         boolean NOT NULL DEFAULT false,
  UNIQUE (channel_id, platform)
);

CREATE TABLE sources (                              -- every URL we relied on
  id              bigserial PRIMARY KEY,
  url             text NOT NULL UNIQUE,
  publisher       text,
  published_at    date,
  retrieved_at    timestamptz NOT NULL DEFAULT now(),
  reliability     smallint CHECK (reliability BETWEEN 0 AND 100)
);

CREATE TABLE topics (
  id              bigserial PRIMARY KEY,
  channel_id      text NOT NULL REFERENCES channels(id),
  title           text NOT NULL,
  normalized      text NOT NULL,                    -- lowercased, stemmed: cheap duplicate check
  fingerprint     bytea,                            -- simhash / embedding hash for near-duplicates
  status          text NOT NULL DEFAULT 'candidate'
                  CHECK (status IN ('candidate','research','approved','rejected','archived','used')),
  score           numeric(5,2),
  score_breakdown jsonb,                            -- per-criterion score + weight + evidence
  qa              jsonb,                            -- audience, claims, sensitivity, advertiser suitability
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (channel_id, normalized)
);

CREATE TABLE topic_sources (topic_id bigint REFERENCES topics(id), source_id bigint REFERENCES sources(id),
  PRIMARY KEY (topic_id, source_id));

CREATE TABLE claims (                               -- fact check ledger: nothing unverified reaches a script
  id              bigserial PRIMARY KEY,
  topic_id        bigint NOT NULL REFERENCES topics(id),
  text            text NOT NULL,
  status          text NOT NULL DEFAULT 'unverified'
                  CHECK (status IN ('unverified','verified','disputed','removed','needs_human')),
  source_ids      bigint[] NOT NULL DEFAULT '{}'
);

CREATE TABLE productions (
  id              text PRIMARY KEY,                 -- 'P-2026-11-0001'
  channel_id      text NOT NULL REFERENCES channels(id),
  topic_id        bigint NOT NULL REFERENCES topics(id),
  format          text NOT NULL,                    -- 'short-9x16', 'long-16x9'
  template        text NOT NULL,                    -- storytelling template id (for A/B analysis)
  hook_type       text,
  status          text NOT NULL DEFAULT 'queued' CHECK (status IN (
                    'queued','scripting','script_qa','storyboard','assets','tts','subtitles',
                    'rendering','video_qa','awaiting_review','revision','approved','scheduled',
                    'published','rejected','failed')),
  storage_path    text NOT NULL,                    -- /content-production/projects/YYYY/MM/<id>/
  cost_usd        numeric(10,4) NOT NULL DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE artifacts (                            -- versioned files: script, storyboard, audio, srt, render, thumbnail, metadata
  id              bigserial PRIMARY KEY,
  production_id   text NOT NULL REFERENCES productions(id),
  kind            text NOT NULL,
  version         int  NOT NULL,
  path            text NOT NULL,
  sha256          text NOT NULL,
  meta            jsonb NOT NULL DEFAULT '{}',      -- duration, resolution, loudness, model used...
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (production_id, kind, version)
);

CREATE TABLE assets (                               -- licensing ledger for every third-party file
  id              bigserial PRIMARY KEY,
  provider        text NOT NULL,                    -- pexels, pixabay, own, generated
  provider_id     text,
  url             text,
  license         text NOT NULL,
  attribution     text,
  sha256          text NOT NULL UNIQUE,
  path            text NOT NULL
);
CREATE TABLE production_assets (production_id text REFERENCES productions(id), asset_id bigint REFERENCES assets(id),
  PRIMARY KEY (production_id, asset_id));

CREATE TABLE qa_reports (
  id              bigserial PRIMARY KEY,
  production_id   text NOT NULL REFERENCES productions(id),
  render_artifact bigint NOT NULL REFERENCES artifacts(id),
  passed          boolean NOT NULL,
  score           numeric(5,2),
  checks          jsonb NOT NULL,                   -- each check: name, value, threshold, pass
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE approvals (                            -- binds a human or enabled-bot approval to exact file hashes
  id              bigserial PRIMARY KEY,
  production_id   text NOT NULL REFERENCES productions(id),
  decision        text NOT NULL CHECK (decision IN ('approve','revise','reject')),
  reviewer        text NOT NULL,
  render_sha256   text NOT NULL,
  metadata_sha256 text NOT NULL,
  notes           text,
  decided_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE publications (
  id              bigserial PRIMARY KEY,
  production_id   text NOT NULL REFERENCES productions(id),
  platform_account_id bigint NOT NULL REFERENCES platform_accounts(id),
  approval_id     bigint NOT NULL REFERENCES approvals(id),
  status          text NOT NULL DEFAULT 'scheduled'
                  CHECK (status IN ('scheduled','uploading','processing','published','failed','removed')),
  scheduled_for   timestamptz NOT NULL,
  external_video_id text,
  url             text,
  error           text,
  attempts        int NOT NULL DEFAULT 0,
  UNIQUE (production_id, platform_account_id)       -- never publish the same production twice to one account
);

CREATE TABLE metrics_snapshots (                    -- platform-native metric names; never mixed across platforms
  publication_id  bigint NOT NULL REFERENCES publications(id),
  age_bucket      text NOT NULL CHECK (age_bucket IN ('24h','48h','7d','28d')),
  collected_at    timestamptz NOT NULL DEFAULT now(),
  metrics         jsonb NOT NULL,
  PRIMARY KEY (publication_id, age_bucket)
);

CREATE TABLE revenue (                              -- actuals only; projections live in reports, never here
  id              bigserial PRIMARY KEY,
  channel_id      text NOT NULL REFERENCES channels(id),
  source          text NOT NULL,                    -- adsense, affiliate:<program>, sponsor
  period_start    date NOT NULL,
  period_end      date NOT NULL,
  amount_usd      numeric(12,2) NOT NULL,
  production_id   text REFERENCES productions(id)
);

CREATE TABLE jobs (                                 -- worker queue (Postgres SKIP LOCKED; Redis only if this proves too slow)
  id              bigserial PRIMARY KEY,
  kind            text NOT NULL,                    -- tts, render, asr, llm, research
  production_id   text REFERENCES productions(id),
  payload         jsonb NOT NULL,
  status          text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','dead')),
  priority        int  NOT NULL DEFAULT 100,
  attempts        int  NOT NULL DEFAULT 0,
  max_attempts    int  NOT NULL DEFAULT 3,
  worker          text,
  heartbeat_at    timestamptz,
  run_after       timestamptz NOT NULL DEFAULT now(),
  error           text,
  idempotency_key text UNIQUE,
  timeout_s       int  NOT NULL DEFAULT 1800,
  result          jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX jobs_ready ON jobs (kind, priority, run_after) WHERE status = 'queued';
CREATE INDEX jobs_running ON jobs (heartbeat_at) WHERE status = 'running';

CREATE TABLE workers (                              -- heartbeats: drives health checks and the future animated office
  name            text PRIMARY KEY,
  kind            text NOT NULL,
  host            text NOT NULL,
  state           text NOT NULL CHECK (state IN ('working','idle','down')),
  current_job     bigint REFERENCES jobs(id),
  heartbeat_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE events (                               -- append-only audit log
  id              bigserial PRIMARY KEY,
  at              timestamptz NOT NULL DEFAULT now(),
  actor           text NOT NULL,                    -- workflow id, worker name or user
  entity          text NOT NULL,
  entity_id       text NOT NULL,
  action          text NOT NULL,
  detail          jsonb
);

CREATE TABLE ai_usage (                             -- local and paid inference, for cost per video
  id              bigserial PRIMARY KEY,
  production_id   text REFERENCES productions(id),
  provider        text NOT NULL,                    -- llama.cpp, ollama, anthropic...
  model           text NOT NULL,
  task            text NOT NULL,
  input_tokens    int, output_tokens int,
  seconds         numeric(8,2),
  cost_usd        numeric(10,4) NOT NULL DEFAULT 0,
  at              timestamptz NOT NULL DEFAULT now()
);
