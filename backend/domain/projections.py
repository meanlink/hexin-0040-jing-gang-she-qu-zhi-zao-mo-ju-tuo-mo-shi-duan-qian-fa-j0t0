from datetime import timedelta
from hashlib import sha256
import json

from core.errors import DomainError
from domain.loads import load
from domain.timelines import snapshot
from domain.weibull import fit_weibull


def projection(conn, ref):
    record = conn.execute(
        """SELECT p.*,l.loaded_at FROM release_projections p JOIN rack_loads l USING (load_ref)
           WHERE p.load_ref=%s""", (ref,),
    ).fetchone()
    if record is None:
        raise DomainError(404, "No elapsed-time forecast for this load")
    return {**record, "window_starts": record["loaded_at"] + timedelta(minutes=record["earliest_min"]),
            "window_ends": record["loaded_at"] + timedelta(minutes=record["latest_min"])}


def estimate(conn, ref):
    current = load(conn, ref, lock=True)
    if conn.execute("SELECT 1 FROM release_projections WHERE load_ref=%s", (ref,)).fetchone():
        return projection(conn, ref)
    training = snapshot(conn)
    forecast = fit_weibull(training)
    low, high = forecast.advisory_minutes(current)
    digest = sha256(json.dumps(training, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    conn.execute(
        """INSERT INTO release_projections
           (load_ref,timeline_fingerprint,observed_events,right_censored,weibull_shape,
            log_scale_intercept,unit_coefficient,form_coefficient,negative_log_likelihood,earliest_min,latest_min)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (ref, digest, forecast.observed, forecast.censored, forecast.shape, *forecast.coefficients,
         forecast.negative_log_likelihood, low, high),
    )
    return projection(conn, ref)
