CREATE TABLE cooling_racks (
    code text PRIMARY KEY,
    room text NOT NULL,
    unit_capacity smallint NOT NULL CHECK (unit_capacity BETWEEN 1 AND 12)
);

CREATE TABLE rack_loads (
    load_ref text PRIMARY KEY,
    rack_code text NOT NULL REFERENCES cooling_racks(code),
    mold_form text NOT NULL CHECK (mold_form IN ('simple', 'detailed')),
    units smallint NOT NULL CHECK (units BETWEEN 1 AND 12),
    loaded_at timestamptz NOT NULL,
    phase text NOT NULL DEFAULT 'occupied'
        CHECK (phase IN ('occupied', 'check_reserved', 'held', 'awaiting_release', 'released')),
    loaded_by text NOT NULL REFERENCES users(username)
);
CREATE UNIQUE INDEX a_rack_has_only_one_unreleased_load
    ON rack_loads (rack_code) WHERE phase <> 'released';
