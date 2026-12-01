CREATE TABLE rack_release_signs (
    load_ref text PRIMARY KEY REFERENCES rack_loads(load_ref),
    check_ref text NOT NULL UNIQUE,
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (check_ref,load_ref) REFERENCES mock_observations(check_ref,load_ref)
);
