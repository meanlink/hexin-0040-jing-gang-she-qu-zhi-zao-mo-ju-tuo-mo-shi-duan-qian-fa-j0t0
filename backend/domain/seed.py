from math import ceil, exp, log1p
from random import Random


def generated_timelines():
    random = Random(940531)
    for index in range(72):
        units = (index % 9) + 2
        detailed = index % 2
        scale = exp(3.85 + (units - 6) * 0.09 + detailed * 0.39)
        virtual_event = max(5, ceil(scale * (-log1p(-random.uniform(0.05, 0.97))) ** (1 / 2.15)))
        watched_for = random.choice((40, 60, 75, 90, 130))
        event_seen = virtual_event <= watched_for
        yield (f"SIM-{index+1:03d}", "detailed" if detailed else "simple", units,
               min(virtual_event, watched_for), event_seen)


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO cooling_racks (code,room,unit_capacity)
               VALUES (%s,%s,%s) ON CONFLICT (code) DO NOTHING""",
            [("RACK-N01", "North demo alcove", 8), ("RACK-N02", "North demo alcove", 4),
             ("RACK-W01", "West simulation table", 12)],
        )
        cursor.executemany(
            """INSERT INTO simulated_timelines (trace_ref,mold_form,units,elapsed_minutes,release_seen)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT (trace_ref) DO NOTHING""", list(generated_timelines()),
        )
