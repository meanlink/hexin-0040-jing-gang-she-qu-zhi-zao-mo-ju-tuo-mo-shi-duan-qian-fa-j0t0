CREATE TABLE simulated_timelines (
    trace_ref text PRIMARY KEY,
    mold_form text NOT NULL CHECK (mold_form IN ('simple', 'detailed')),
    units smallint NOT NULL CHECK (units BETWEEN 1 AND 12),
    elapsed_minutes int NOT NULL CHECK (elapsed_minutes BETWEEN 5 AND 3000),
    release_seen boolean NOT NULL
);

CREATE TABLE release_projections (
    load_ref text PRIMARY KEY REFERENCES rack_loads(load_ref),
    timeline_fingerprint char(64) NOT NULL,
    observed_events int NOT NULL CHECK (observed_events >= 8),
    right_censored int NOT NULL CHECK (right_censored >= 4),
    weibull_shape numeric(12,8) NOT NULL CHECK (weibull_shape > 0),
    log_scale_intercept numeric(12,8) NOT NULL,
    unit_coefficient numeric(12,8) NOT NULL,
    form_coefficient numeric(12,8) NOT NULL,
    negative_log_likelihood numeric(17,8) NOT NULL,
    earliest_min int NOT NULL CHECK (earliest_min > 0),
    latest_min int NOT NULL CHECK (latest_min >= earliest_min)
);
