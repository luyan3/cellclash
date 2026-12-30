"""Show what SkipNewCell keeps for two independently exported ring rows."""

import argparse
from pathlib import Path

import gdsfactory as gf
from klayout import db

from cellclash import scan
from cellclash.cli import exports


def export_row(folder, middle_nm):
    # This standalone example owns the gdsfactory session. Each file gets
    # an independent namespace, like exports from two separate processes.
    gf.clear_cache()
    gf.gpdk.PDK.activate()
    die = gf.Component(f"DIE_{middle_nm}")
    row = gf.Component("RING_ROW")
    for i, nm in enumerate((160, middle_nm, 260)):
        ring = gf.c.ring_single(radius=5, gap=nm / 1000, length_x=4, length_y=0.6)
        (row << ring).move((24 * i, 0))
    die << row
    path = folder / f"gap{middle_nm}.gds"
    die.write_gds(path)
    return path


def covered(layout, name):
    shapes = layout.cell(name).begin_shapes_rec(layout.find_layer(1, 0))
    return db.Region(shapes).merged()


def try_skip(first, second, expected):
    merged = db.Layout()
    opts = db.LoadLayoutOptions()
    opts.cell_conflict_resolution = db.LoadLayoutOptions.SkipNewCell
    for path in (first, second):
        merged.read(str(path), opts)
    for i, path in enumerate((first, second)):
        separate = db.Layout()
        separate.read(str(path))
        name = separate.top_cell().name
        delta = covered(separate, name) ^ covered(merged, name)
        area2 = sum(p.area2() for p in delta.each())
        if area2 != (expected if i else 0):
            raise RuntimeError(f"Unexpected geometry for {name} after SkipNewCell")
        print(f"{first.name} first, {name} XOR vs its own file: {area2 * merged.dbu**2 / 2:g} µm²")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="new directory for both GDS files and the report")
    folder = parser.parse_args().folder
    folder.mkdir(parents=True, exist_ok=False)
    a, b = (export_row(folder, gap) for gap in (180, 220))
    report = scan([a, b])
    changes = [p for p in report["pairs"] if p["state"] != "same_records"]
    if len(changes) != 1 or changes[0]["name"] != "RING_ROW":
        raise RuntimeError("Expected just RING_ROW to change among the shared names")
    layer = next(item for item in changes[0]["layers"] if item["layer"] == "1/0")
    area2 = layer["xor_area2_dbu"]
    if area2 <= 0:
        raise RuntimeError("Expected a nonzero mask change on layer 1/0")
    try_skip(a, b, area2)
    try_skip(b, a, area2)
    report.update(synthetic=True, example="gdsfactory-rings")
    exports(report, folder)


if __name__ == "__main__":
    main()
