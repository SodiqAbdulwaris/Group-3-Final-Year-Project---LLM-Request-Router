CREATE TABLE IF NOT EXISTS router_budget (
    singleton boolean PRIMARY KEY CHECK (singleton),
    limit_micros bigint NOT NULL CHECK (limit_micros >= 0),
    spent_micros bigint NOT NULL DEFAULT 0 CHECK (spent_micros >= 0),
    reserved_micros bigint NOT NULL DEFAULT 0 CHECK (reserved_micros >= 0),
    breaches bigint NOT NULL DEFAULT 0 CHECK (breaches >= 0),
    frozen boolean NOT NULL DEFAULT false
);

ALTER TABLE router_budget ADD COLUMN IF NOT EXISTS frozen boolean NOT NULL DEFAULT false;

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
CREATE INDEX IF NOT EXISTS router_request_recent ON router_request (created_at DESC);
CREATE INDEX IF NOT EXISTS router_attempt_request ON router_attempt (request_id);
