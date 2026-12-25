CREATE TABLE IF NOT EXISTS router_budget (
    singleton boolean PRIMARY KEY CHECK (singleton),
    limit_micros bigint NOT NULL CHECK (limit_micros >= 0),
    spent_micros bigint NOT NULL DEFAULT 0 CHECK (spent_micros >= 0),
    reserved_micros bigint NOT NULL DEFAULT 0 CHECK (reserved_micros >= 0),
    breaches bigint NOT NULL DEFAULT 0 CHECK (breaches >= 0),
    frozen boolean NOT NULL DEFAULT false
);

ALTER TABLE router_budget ADD COLUMN IF NOT EXISTS frozen boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS router_workspace (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    management_digest bytea NOT NULL UNIQUE,
    revision bigint NOT NULL DEFAULT 1,
    limit_micros bigint NOT NULL CHECK (limit_micros >= 0),
    spent_micros bigint NOT NULL DEFAULT 0 CHECK (spent_micros >= 0),
    reserved_micros bigint NOT NULL DEFAULT 0 CHECK (reserved_micros >= 0),
    frozen boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS router_workspace_provider (
    workspace_id uuid NOT NULL REFERENCES router_workspace(id),
    id text NOT NULL,
    provider text NOT NULL,
    configuration jsonb NOT NULL,
    credential bytea NOT NULL,
    PRIMARY KEY (workspace_id, id)
);

ALTER TABLE router_workspace_provider ADD COLUMN IF NOT EXISTS connection_revision uuid NOT NULL DEFAULT gen_random_uuid();
ALTER TABLE router_workspace_provider ADD COLUMN IF NOT EXISTS calibration jsonb NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS router_workspace_calibration (
    workspace_id uuid NOT NULL REFERENCES router_workspace(id),
    id uuid NOT NULL,
    deployment text NOT NULL,
    intent_digest bytea NOT NULL,
    status text NOT NULL CHECK (status IN ('running', 'completed', 'failed', 'interrupted')),
    expires_at timestamptz NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY (workspace_id, id)
);

CREATE UNIQUE INDEX IF NOT EXISTS router_workspace_calibration_active ON router_workspace_calibration (workspace_id)
    WHERE status = 'running';

CREATE TABLE IF NOT EXISTS router_workspace_key (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES router_workspace(id),
    label text NOT NULL,
    prefix text NOT NULL,
    digest bytea NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS router_workspace_keys ON router_workspace_key (workspace_id);

CREATE TABLE IF NOT EXISTS router_attempt (
    id uuid PRIMARY KEY,
    request_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    deployment text NOT NULL,
    provider_model text NOT NULL,
    input_rate numeric NOT NULL,
    output_rate numeric NOT NULL,
    reserved_micros bigint NOT NULL CHECK (reserved_micros >= 0),
    actual_micros bigint CHECK (actual_micros >= 0),
    prompt_tokens integer,
    completion_tokens integer,
    state text NOT NULL CHECK (state IN ('pending', 'completed', 'failed', 'uncertain')),
    outcome text,
    upstream_request_id text,
    elapsed_ms integer,
    settled_at timestamptz
);
ALTER TABLE router_attempt ADD COLUMN IF NOT EXISTS upstream_request_id text;
ALTER TABLE router_attempt ADD COLUMN IF NOT EXISTS workspace_id uuid REFERENCES router_workspace(id);
CREATE INDEX IF NOT EXISTS router_attempt_recent ON router_attempt (created_at DESC);
CREATE INDEX IF NOT EXISTS router_attempt_unresolved ON router_attempt (created_at)
    WHERE state IN ('pending', 'uncertain') AND settled_at IS NULL;

CREATE TABLE IF NOT EXISTS router_request (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL CHECK (status IN ('completed', 'refused', 'failed')),
    code text NOT NULL,
    task text NOT NULL,
    elapsed_ms integer NOT NULL,
    decision jsonb NOT NULL
);
ALTER TABLE router_request ADD COLUMN IF NOT EXISTS workspace_id uuid REFERENCES router_workspace(id);
CREATE INDEX IF NOT EXISTS router_request_recent ON router_request (created_at DESC);
CREATE INDEX IF NOT EXISTS router_attempt_request ON router_attempt (request_id);
