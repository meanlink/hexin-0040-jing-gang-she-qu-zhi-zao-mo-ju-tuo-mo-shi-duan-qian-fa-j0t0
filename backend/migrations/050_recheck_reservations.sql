CREATE TABLE recheck_reservations (
    load_ref text NOT NULL REFERENCES rack_loads(load_ref),
    round_no int NOT NULL CHECK (round_no >= 2),
    room text NOT NULL,
    window_start timestamptz NOT NULL,
    window_end timestamptz NOT NULL CHECK (window_end > window_start),
    not_before timestamptz NOT NULL,
    slot_at timestamptz,
    status text NOT NULL DEFAULT 'waitlisted'
        CHECK (status IN ('scheduled', 'waitlisted', 'confirmed', 'fulfilled')),
    wait_reason text,
    requested_by text NOT NULL REFERENCES users(username),
    requested_at timestamptz NOT NULL DEFAULT now(),
    confirmed_by text REFERENCES users(username),
    confirmed_at timestamptz,
    PRIMARY KEY (load_ref, round_no),
    CHECK (status <> 'scheduled' OR slot_at IS NOT NULL),
    CHECK (status <> 'waitlisted' OR (slot_at IS NULL AND wait_reason IS NOT NULL)),
    CHECK (status NOT IN ('confirmed', 'fulfilled')
           OR (slot_at IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL))
);

-- One on-duty attendant per room: a single active recheck per room and quarter-hour.
CREATE UNIQUE INDEX one_active_recheck_per_room_slot
    ON recheck_reservations (room, slot_at) WHERE status IN ('scheduled', 'confirmed');
