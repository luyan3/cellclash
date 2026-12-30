"""Read the two synthetic GDS files from gdsfactory_pair.py in a new process."""

import sys
from pathlib import Path

import gdsfactory as gf
import kfactory as kf
from kfactory import utilities

from cellclash import scan

folder = Path(sys.argv[1])
inputs = [folder / f"{name}.gds" for name in ("first", "second")]
output = folder / "assembly.gds"
if output.exists():
    raise SystemExit("assembly.gds already exists. Generate the example in a fresh directory.")


def require_shared_records(files, count):
    pairs = scan(files)["pairs"]
    if len(pairs) != count or any(pair["state"] != "same_records" for pair in pairs):
        raise SystemExit("Unexpected shared cells. Inspect the files with cellclash scan.")
    print(f"{count} shared-name comparisons matched")


require_shared_records(inputs, 2)
gf.gpdk.PDK.activate()
opts = utilities.load_layout_options()
opts.cell_conflict_resolution = kf.kdb.LoadLayoutOptions.SkipNewCell
for path in inputs:
    kf.kcl.read(str(path), options=opts, register_cells=False)

top = gf.Component("assembly")
for i, name in enumerate(("first", "second", "second")):
    (top << kf.kcl[name]).move((0, -300 * i))
top.write_gds(output)

layout = kf.kdb.Layout()
layout.read(str(output))
refs = sorted((ref.cell.name, ref.trans.disp.y * layout.dbu) for ref in layout.top_cell().each_inst())
if layout.cells() != 5 or refs != [("first", 0), ("second", -600), ("second", -300)]:
    raise SystemExit(f"Unexpected hierarchy after readback: {refs}")
print("Assembly read back with five cells and three placements", refs)
require_shared_records([*inputs, output], 8)
