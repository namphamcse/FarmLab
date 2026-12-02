-- PostgreSQL reference schema for the MVP. Apply only to an empty test database.
-- Production schema changes go through the three Alembic revisions below.
BEGIN;

-- 001_farms (F1)
CREATE TABLE farms (
    id uuid PRIMARY KEY,
    name text NOT NULL CHECK (name ~ '[^[:space:]]'),
    area_m2 double precision NOT NULL CHECK (area_m2 > 0 AND area_m2 < 'Infinity'),
    weather text NOT NULL CHECK (weather IN ('sunny', 'cloudy', 'rainy', 'storm')),
    soil_type text NOT NULL CHECK (soil_type IN ('sandy', 'loam', 'clay')),
    initial_moisture_percent double precision NOT NULL
        CHECK (initial_moisture_percent BETWEEN 0 AND 100),
    speed_multiplier smallint NOT NULL CHECK (speed_multiplier IN (1, 60, 360)),
    random_seed numeric NOT NULL CHECK (
        random_seed >= 0 AND random_seed < 'Infinity'::numeric
        AND random_seed = trunc(random_seed)
    ),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 002_runs_workers_readings (F3)
CREATE TABLE worker_nodes (
    id text PRIMARY KEY CHECK (id ~ '^[A-Za-z0-9_-]{1,64}$'),
    last_seen_at timestamptz,
    last_heartbeat_at timestamptz
);

CREATE TABLE simulation_runs (
    id uuid PRIMARY KEY,
    farm_id uuid NOT NULL REFERENCES farms (id),
    worker_id text REFERENCES worker_nodes (id),
    status text NOT NULL DEFAULT 'READY'
        CHECK (status IN ('READY', 'RUNNING', 'PAUSED', 'STOPPED')),
    farm_config jsonb NOT NULL CHECK (jsonb_typeof(farm_config) = 'object'),
    initial_simulated_time timestamptz NOT NULL,
    pending_command_id uuid,
    last_lifecycle_sequence bigint CHECK (last_lifecycle_sequence > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    stopped_at timestamptz,
    stop_reason text CHECK (stop_reason IN ('user_stop', 'worker_lost')),
    CONSTRAINT run_has_owner_when_active CHECK (
        (status NOT IN ('RUNNING', 'PAUSED') AND pending_command_id IS NULL)
        OR worker_id IS NOT NULL
    ),
    CONSTRAINT run_stop_fields_consistent CHECK (
        (status = 'STOPPED' AND stopped_at IS NOT NULL AND stop_reason IS NOT NULL
            AND pending_command_id IS NULL)
        OR (status <> 'STOPPED' AND stopped_at IS NULL AND stop_reason IS NULL)
    ),
    CONSTRAINT run_event_owner_key UNIQUE (id, worker_id)
);

CREATE UNIQUE INDEX one_open_run_per_farm
    ON simulation_runs (farm_id) WHERE status <> 'STOPPED';
CREATE INDEX simulation_runs_farm_history ON simulation_runs (farm_id, created_at, id);
CREATE INDEX simulation_runs_worker_open
    ON simulation_runs (worker_id) WHERE status <> 'STOPPED' AND worker_id IS NOT NULL;

-- One receipt per message across telemetry, lifecycle, actions and heartbeat.
CREATE TABLE worker_events (
    event_id uuid PRIMARY KEY,
    worker_id text NOT NULL REFERENCES worker_nodes (id),
    simulation_id uuid,
    sequence bigint CHECK (sequence > 0),
    type text NOT NULL CHECK (type IN (
        'TELEMETRY', 'ACTION_APPLIED', 'ACTION_FAILED', 'SIMULATION_STATUS_CHANGED',
        'COMMAND_FAILED', 'WORKER_HEARTBEAT'
    )),
    received_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT worker_event_scope CHECK (
        (type = 'WORKER_HEARTBEAT' AND simulation_id IS NULL AND sequence IS NULL)
        OR (type <> 'WORKER_HEARTBEAT' AND simulation_id IS NOT NULL AND sequence IS NOT NULL)
    ),
    CONSTRAINT worker_event_run_owner FOREIGN KEY (simulation_id, worker_id)
        REFERENCES simulation_runs (id, worker_id),
    CONSTRAINT worker_event_run_sequence UNIQUE (simulation_id, sequence)
);

-- Run, owner and sequence are available through worker_events.
CREATE TABLE sensor_readings (
    event_id uuid PRIMARY KEY REFERENCES worker_events (event_id),
    simulated_time timestamptz NOT NULL,
    temperature_c double precision NOT NULL
        CHECK (temperature_c > '-Infinity' AND temperature_c < 'Infinity'),
    air_humidity_percent double precision NOT NULL CHECK (air_humidity_percent BETWEEN 0 AND 100),
    light_lux double precision NOT NULL CHECK (light_lux >= 0 AND light_lux < 'Infinity'),
    rainfall_mm_h double precision NOT NULL CHECK (rainfall_mm_h >= 0 AND rainfall_mm_h < 'Infinity'),
    wind_speed_m_s double precision NOT NULL CHECK (wind_speed_m_s >= 0 AND wind_speed_m_s < 'Infinity'),
    soil_moisture_percent double precision NOT NULL CHECK (soil_moisture_percent BETWEEN 0 AND 100),
    nitrogen_mg_kg double precision NOT NULL CHECK (nitrogen_mg_kg >= 0 AND nitrogen_mg_kg < 'Infinity'),
    phosphorus_mg_kg double precision NOT NULL CHECK (phosphorus_mg_kg >= 0 AND phosphorus_mg_kg < 'Infinity'),
    potassium_mg_kg double precision NOT NULL CHECK (potassium_mg_kg >= 0 AND potassium_mg_kg < 'Infinity')
);

-- 003_commands (F2)
CREATE TABLE simulation_commands (
    command_id uuid PRIMARY KEY,
    simulation_id uuid NOT NULL REFERENCES simulation_runs (id),
    type text NOT NULL CHECK (type IN (
        'SIMULATION_START', 'SIMULATION_PAUSE', 'SIMULATION_RESUME', 'SIMULATION_STOP',
        'IRRIGATE', 'FERTILIZE', 'CHANGE_WEATHER'
    )),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    status text NOT NULL DEFAULT 'pending_publish'
        CHECK (status IN ('pending_publish', 'queued', 'applied', 'failed')),
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    failure_source text CHECK (failure_source IN ('publish', 'worker', 'worker_lost')),
    error_code text,
    error_message text,
    CONSTRAINT command_in_run UNIQUE (simulation_id, command_id),
    CONSTRAINT command_outcome_consistent CHECK (
        (status IN ('pending_publish', 'queued') AND finished_at IS NULL
            AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL)
        OR (status = 'applied' AND finished_at IS NOT NULL
            AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL)
        OR (status = 'failed' AND finished_at IS NOT NULL
            AND failure_source IS NOT NULL AND error_code IS NOT NULL)
    )
);

CREATE INDEX simulation_commands_run_history
    ON simulation_commands (simulation_id, created_at, command_id);

ALTER TABLE simulation_runs ADD CONSTRAINT pending_command_in_same_run
    FOREIGN KEY (id, pending_command_id)
    REFERENCES simulation_commands (simulation_id, command_id);

COMMIT;
