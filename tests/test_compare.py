"""Exercise actual KLayout streams, including OASIS and GDSII."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from klayout import db

from cellclash import scan
from cellclash.cli import main
from cellclash.sample import examples


def source(path, name="CELL", *, width=100, dbu=0.001, layer=(1, 0), label=None, prop=None):
    ly = db.Layout()
    ly.dbu = dbu
    cell = ly.create_cell(name)
    shape = cell.shapes(ly.layer(*layer)).insert(db.Box(0, 0, width, 100))
    if label is not None:
        cell.shapes(ly.layer(20, 3)).insert(db.Text(label, db.Trans(4, 6)))
    if prop is not None:
        shape.set_property(1, prop)
    ly.write(str(path))
    return path


def test_mixed_formats_and_descendant_changes(tmp_path):
    paths = examples(tmp_path)
    original = [f.read_bytes() for f in paths]
    data = scan(paths)
    assert [f.read_bytes() for f in paths] == original
    assert len(data["pairs"]) == 8
    pairs = {row["name"]: row for row in data["pairs"] if row["files"] == [0, 1]}
    assert pairs["COUPLER"]["layers"][0]["xor_area2_dbu"] == 2_560_000
    assert pairs["COUPLER"]["layers"][0]["xor_bbox_dbu"] == [-8000, -5970, 8000, -5430]
    arr = pairs["COUPLER_ARRAY"]
    assert arr["state"] == "mask_changed"
    assert arr["changes"] == [{"cell": "COUPLER", "fields": ["instances"]}]
    assert arr["layers"][0]["xor_area2_dbu"] == 7_680_000
    assert pairs["RING"]["state"] == pairs["THROUGH"]["state"] == "same_records"
    assert pairs["FIBRE_PORT"]["state"] == "records_changed"
    assert pairs["FIBRE_PORT"]["changes"][0]["fields"] == ["labels"]
    assert "OUT" in pairs["FIBRE_PORT"]["changes"][0]["label_examples"][1][0]
    assert pairs["HEATER"]["state"] == "records_changed"
    assert pairs["HEATER"]["layers"][0]["xor_nonempty"] is False
    assert sum(p["state"] == "unresolved" for p in data["pairs"]) == 2


def test_layer_datatype_change(tmp_path):
    a = source(tmp_path / "a.gds")
    b = source(tmp_path / "b.gds", layer=(1, 1))
    row = scan([a, b])["pairs"][0]
    assert row["state"] == "mask_changed"
    assert [(l["layer"], l["xor_area2_dbu"]) for l in row["layers"]] == [
        ("1/0", 20_000),
        ("1/1", 20_000),
    ]


def test_shared_parent_different_children_equal_coverage(tmp_path):
    files = []
    for child_name in ("ONE", "TWO"):
        ly = db.Layout()
        top = ly.create_cell("DEVICE")
        child = ly.create_cell(child_name)
        child.shapes(ly.layer(1, 0)).insert(db.Box(0, 0, 3, 8))
        top.insert(db.CellInstArray(child.cell_index(), db.Trans(1, True, 20, 30)))
        files.append(tmp_path / (child_name + ".oas"))
        ly.write(str(files[-1]))
    (pair,) = scan(files)["pairs"]
    assert pair["state"] == "records_changed"
    assert pair["layers"][0]["xor_nonempty"] is False
    assert pair["changes"] == [{"cell": "DEVICE", "fields": ["instances"]}]


def test_metadata_and_shape_properties(tmp_path):
    a = source(tmp_path / "a.gds", prop="p1")
    b = source(tmp_path / "b.gds", prop="p2")
    assert scan([a, b])["pairs"][0]["state"] == "records_changed"
    for i, path in enumerate([a, b]):
        ly = db.Layout()
        c = ly.create_cell("chip")
        c.add_meta_info(db.LayoutMetaInfo("port-name", str(i), "", True))
        ly.write(str(path))
    row = scan([a, b])["pairs"][0]
    assert row["changes"][0]["fields"] == ["cell metadata"]


def test_unresolved_and_budget(tmp_path):
    a, b, c = examples(tmp_path)
    assert scan([a, c])["pairs"][0]["state"] == "unresolved"
    large = next(p for p in scan([a, b], limit=5)["pairs"] if p["name"] == "COUPLER_ARRAY")
    assert large["state"] == "unresolved"
    assert "exceeds" in large["reason"]
    assert "layers" not in large
    with pytest.raises(ValueError):
        scan([a, b], limit=0)


def test_off_axis(tmp_path):
    files = [tmp_path / "a.gds", tmp_path / "b.oas"]
    for path in files:
        ly = db.Layout()
        sub = ly.create_cell("SUB")
        sub.shapes(ly.layer(1, 0)).insert(db.Box(0, 0, 40, 50))
        ly.create_cell("TOP").insert(
            db.CellInstArray(sub.cell_index(), db.ICplxTrans(1, 35, False, 0, 0))
        )
        ly.write(str(path))
    row = next(p for p in scan(files)["pairs"] if p["name"] == "TOP")
    assert row["state"] == "unresolved"
    assert "orthogonal" in row["reason"]


def test_triangle_half_grid_area(tmp_path):
    files = [tmp_path / "a.gds", tmp_path / "b.gds"]
    for n, path in enumerate(files):
        ly = db.Layout()
        c = ly.create_cell("TRIANGLE")
        c.shapes(ly.layer(1, 0)).insert(db.Box(10, 10, 100, 100))
        if n:
            c.shapes(ly.layer(1, 0)).insert(
                db.Polygon([db.Point(0, 0), db.Point(1, 0), db.Point(0, 1)])
            )
        ly.write(str(path))
    layer = scan(files)["pairs"][0]["layers"][0]
    assert layer["xor_nonempty"] and layer["xor_area2_dbu"] == 1


def test_cli_output_and_no_overwrite(tmp_path):
    a = source(tmp_path / "a.gds", label="</script><script>alert(1)</script>")
    b = source(tmp_path / "b.gds", width=101)
    directory = tmp_path / "output"
    cmd = [sys.executable, "-m", "cellclash", "scan", str(a), str(b), "-o", str(directory)]
    run = subprocess.run(cmd, check=False, capture_output=True, text=True)
    assert run.returncode == 1 and "mask_changed" in run.stdout
    html = (directory / "index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    assert "\\u003c/script" in html
    assert (
        json.loads((directory / "report.json").read_text())["pairs"][0]["state"] == "mask_changed"
    )
    assert main(["scan", str(a), str(b), "-o", str(directory)]) == 2
    assert main(["demo", "-o", str(directory)]) == 2
    assert (directory / "index.html").read_text(encoding="utf-8") == html


def test_cli_exit_codes(tmp_path):
    a = source(tmp_path / "a.gds")
    b = source(tmp_path / "b.oas")
    c = source(tmp_path / "c.oas", name="OTHER")
    d = source(tmp_path / "d.gds", dbu=0.002)
    assert main(["scan", str(a), str(b)]) == 0
    assert main(["scan", str(a), str(c)]) == 0
    assert main(["scan", str(a), str(d)]) == 2
    assert main(["scan", str(a), str(a)]) == 2
    assert main(["scan", str(a)]) == 2
    assert main(["scan", str(a), str(Path(tmp_path) / "missing.gds")]) == 2
    assert main(["demo", "-o", str(tmp_path / "new")]) == 0


def test_compare_with_klayout_import_modes(tmp_path):
    # Control only. Production code never combines files into a shared database.
    first, second, _ = examples(tmp_path)
    for policy, expected in [
        (db.LoadLayoutOptions.SkipNewCell, ["IN"]),
        (db.LoadLayoutOptions.RenameCell, ["IN", "OUT"]),
    ]:
        combined = db.Layout()
        options = db.LoadLayoutOptions()
        options.cell_conflict_resolution = policy
        for path in (first, second):
            combined.read(str(path), options)
        labels = sorted(
            shape.text_string
            for cell in combined.each_cell()
            for shape in cell.shapes(combined.layer(68, 0)).each()
            if shape.is_text()
        )
        assert labels == expected
        assert combined.cell("COUPLER").bbox().bottom == -5930
        if len(expected) == 2:
            assert combined.cell("COUPLER$1").bbox().bottom == -5970
