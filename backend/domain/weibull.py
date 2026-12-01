"""Two-feature Weibull accelerated-failure-time fit with right censoring."""
from dataclasses import dataclass
from math import ceil, exp, log, log1p

import numpy as np
from scipy.optimize import minimize

from core.errors import DomainError


@dataclass(frozen=True)
class Fit:
    coefficients: tuple[float, float, float]
    shape: float
    negative_log_likelihood: float
    observed: int
    censored: int

    def advisory_minutes(self, row):
        eta = exp(float(feature_row(row) @ self.coefficients))
        lo, hi = [eta * (-log1p(-percentile)) ** (1 / self.shape) for percentile in (0.65, 0.85)]
        return max(1, ceil(lo)), max(1, ceil(hi))


def feature_row(row):
    return np.array([1.0, (row["units"] - 6) / 3, float(row["mold_form"] == "detailed")])


def conditional_window_minutes(coefficients, shape, row, elapsed_minutes):
    """Advisory window for a load still binding after elapsed_minutes.

    Uses the stored curve and conditions on clearance exceeding the elapsed
    time: S(q) = (1 - p) * S(t), so (q/eta)^k = (t/eta)^k - ln(1 - p).
    Returns fractional minutes since loading for the 65% and 85% quantiles.
    """
    eta = exp(float(feature_row(row) @ np.asarray([float(c) for c in coefficients])))
    survived = (float(elapsed_minutes) / eta) ** float(shape)
    return tuple(
        eta * (survived - log1p(-percentile)) ** (1 / float(shape))
        for percentile in (0.65, 0.85)
    )


def fit_weibull(rows):
    seen = np.asarray([float(row["release_seen"]) for row in rows])
    observed = int(seen.sum())
    censored = len(rows) - observed
    if observed < 8 or censored < 4:
        raise DomainError(409, "Fit needs at least eight observed clearances and four right-censored timelines")
    design = np.stack([feature_row(row) for row in rows])
    if np.linalg.matrix_rank(design) != 3:
        raise DomainError(409, "Fit needs varied mold forms and load sizes")
    log_minutes = np.log([row["elapsed_minutes"] for row in rows])

    def log_likelihood_objective(parameters):
        slopes, log_shape = parameters[:3], parameters[3]
        shape = exp(log_shape)
        powered_log_time = shape * (log_minutes - design @ slopes)
        cumulative_hazard = np.exp(powered_log_time)
        nll = (cumulative_hazard - seen * (log_shape + powered_log_time - log_minutes)).sum()
        slope_gradient = shape * design.T @ (seen - cumulative_hazard)
        shape_gradient = ((cumulative_hazard - seen) * powered_log_time - seen).sum()
        return float(nll), np.append(slope_gradient, shape_gradient)

    result = minimize(
        log_likelihood_objective, [float(np.median(log_minutes)), 0, 0, 0],
        method="L-BFGS-B", jac=True,
        bounds=[(log(5), log(5000)), (-2, 2), (-2, 2), (-1.4, 2)],
    )
    if not result.success or not np.all(np.isfinite(result.x)):
        raise DomainError(409, "The simulated Weibull fit did not converge")
    return Fit(tuple(float(value) for value in result.x[:3]), exp(result.x[3]),
               float(result.fun), observed, censored)
