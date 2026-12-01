from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError


class RackForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    room: str = Field(min_length=3, max_length=60)
    unit_capacity: int = Field(ge=1, le=12)


def rack(conn, code, *, lock=False):
    sql = "SELECT * FROM cooling_racks WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Cooling rack not found")
    return row


def register(conn, form):
    return conn.execute(
        """INSERT INTO cooling_racks (code,room,unit_capacity)
           VALUES (%(code)s,%(room)s,%(unit_capacity)s) RETURNING *""", form.model_dump(),
    ).fetchone()


def current_load(conn, code):
    return conn.execute(
        """SELECT load_ref,phase,units FROM rack_loads
           WHERE rack_code=%s AND phase <> 'released'""", (code,),
    ).fetchone()


def stockroom(conn, limit):
    return conn.execute(
        """SELECT r.*,l.load_ref,l.phase,l.units FROM cooling_racks r
           LEFT JOIN rack_loads l ON l.rack_code=r.code AND l.phase <> 'released'
           ORDER BY r.code LIMIT %s""", (limit,),
    ).fetchall()
