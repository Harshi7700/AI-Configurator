
-- db/migrations/001_rules_schema.sql

-- 1) one row per parsed block (audit + grouping)
CREATE TABLE IF NOT EXISTS rule_block (
  id            BIGSERIAL PRIMARY KEY,
  excel_base    TEXT NOT NULL,        -- e.g., 'KEY-GR'
  sheet_name    TEXT NOT NULL,
  block_index   INT  NOT NULL,
  feature_group TEXT NOT NULL,        -- e.g., 'EndConnection-BodyMaterial'
  source_json   JSONB NOT NULL,
  created_at    TIMESTAMPTZ DEFAULT NOW()
);


-- --- NEW aggregated constraints table ---
CREATE TABLE IF NOT EXISTS rule_constraint_v2 (
  id             BIGSERIAL PRIMARY KEY,
  excel_base     TEXT      NOT NULL,
  block_id       BIGINT    NOT NULL REFERENCES rule_block(id) ON DELETE CASCADE,
  target_key     TEXT      NOT NULL,
  drivers        JSONB     NOT NULL DEFAULT '{}'::jsonb,   -- driver context (keys -> array of codes)
  allowed_codes  TEXT[]    NOT NULL DEFAULT '{}',
  excluded_codes TEXT[]    NOT NULL DEFAULT '{}',
  default_code   TEXT      NULL,
  eto_codes      TEXT[]    NOT NULL DEFAULT '{}',
  implies_codes  TEXT[]    NOT NULL DEFAULT '{}',
  created_at     TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS rc2_idx_base_target
  ON rule_constraint_v2 (excel_base, target_key);

CREATE INDEX IF NOT EXISTS rc2_idx_drivers_gin
  ON rule_constraint_v2 USING GIN (drivers);

-- PPC Data Table
CREATE TABLE IF NOT EXISTS ppc_data (
  id BIGSERIAL PRIMARY KEY,
  model_name TEXT NOT NULL,
  raw_data JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ppc_data_model_idx ON ppc_data (model_name);

