CREATE TABLE mock_check_windows (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    load_ref text NOT NULL REFERENCES release_projections(load_ref),
    round_no int NOT NULL CHECK (round_no >= 1),
    booked_for timestamptz NOT NULL,
    booked_by text NOT NULL REFERENCES users(username),
    UNIQUE (load_ref, round_no),
    UNIQUE (id, load_ref)
);

CREATE TABLE mock_observations (
    check_ref text PRIMARY KEY,
    load_ref text NOT NULL,
    window_id bigint NOT NULL UNIQUE,
    sensed_at timestamptz NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('still_binding', 'clear_mock')),
    note text NOT NULL,
    operator text NOT NULL REFERENCES users(username),
    FOREIGN KEY (window_id,load_ref) REFERENCES mock_check_windows(id,load_ref),
    UNIQUE (check_ref, load_ref)
);
