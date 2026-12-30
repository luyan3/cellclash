"""Synthetic silicon photonics layouts. Dimensions below are in nanometres."""

from math import cos, pi, sin

from klayout import db


def circle(radius):
    return [
        db.Point(round(radius * cos(i * pi / 96)), round(radius * sin(i * pi / 96)))
        for i in range(192)
    ]


def layout(gap):
    revision = gap == 220
    ly = db.Layout()
    ly.dbu = 0.001
    core = ly.layer(1, 0)
    ring = ly.create_cell("RING")
    annulus = db.Polygon(circle(5250))
    annulus.insert_hole(circle(4750))
    ring.shapes(core).insert(annulus.resolved_holes())
    bus = ly.create_cell("THROUGH")
    bus.shapes(core).insert(db.Box(-8000, -250, 8000, 250))

    coupler = ly.create_cell("COUPLER")
    coupler.insert(db.CellInstArray(ring.cell_index(), db.Trans()))
    coupler.insert(db.CellInstArray(bus.cell_index(), db.Trans(0, -5500 - gap)))
    bank = ly.create_cell("COUPLER_ARRAY")
    bank.insert(
        db.CellInstArray(
            coupler.cell_index(), db.Trans(), db.Vector(20000, 0), db.Vector(0, 0), 3, 1
        )
    )

    pad = ly.create_cell("HEATER")
    metal = ly.layer(10, 0)
    if revision:
        pad.shapes(metal).insert(db.Box(0, 0, 3000, 600))
        pad.shapes(metal).insert(db.Box(3000, 0, 6000, 600))
    else:
        pad.shapes(metal).insert(db.Box(0, 0, 6000, 600))

    port = ly.create_cell("FIBRE_PORT")
    port.shapes(core).insert(db.Box(-1000, -250, 1000, 250))
    port.shapes(ly.layer(68, 0)).insert(db.Text("OUT" if revision else "IN", db.Trans()))
    return ly


def examples(directory):
    """Write new synthetic inputs inside the freshly created demo directory."""
    a, b, c = (directory / name for name in ("gap180.gds", "gap220.oas", "coarse.gds"))
    layout(180).write(str(a))
    layout(220).write(str(b))
    coarse = db.Layout()
    coarse.dbu = 0.002
    coarse.create_cell("THROUGH").shapes(coarse.layer(1, 0)).insert(db.Box(-4000, -125, 4000, 125))
    coarse.write(str(c))
    return [a, b, c]
