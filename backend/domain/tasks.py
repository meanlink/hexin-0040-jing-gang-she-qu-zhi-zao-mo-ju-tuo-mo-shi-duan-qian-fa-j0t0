from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.projections import estimate


def run(conn, kind, payload):
    if kind != "fit_virtual_waiting_time":
        raise DomainError(400, "Worker action is unavailable")
    return jsonable_encoder(estimate(conn, payload["load_ref"]))
