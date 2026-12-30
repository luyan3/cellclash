"""Compare the KLayout records and the physical coverage separately."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from math import isfinite
from pathlib import Path

from klayout import db


def freeze(value):
    """Preserve key types, numeric types and list order in property comparisons."""
    if isinstance(value, dict):
        return frozenset((freeze(k), freeze(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return type(value), tuple(freeze(v) for v in value)
    if isinstance(value, (db.Trans, db.DTrans, db.ICplxTrans, db.DCplxTrans)):
        return (
            type(value),
            value.angle,
            value.is_mirror(),
            value.disp.x,
            value.disp.y,
            getattr(value, "mag", 1),
        )
    if value is None or isinstance(value, (int, float, str, bytes)):
        return type(value), value
    raise ValueError(f"Unsupported property value of type {type(value).__name__}")


@dataclass
class Cell:
    native: db.Cell
    children: set = field(default_factory=set)
    layers: set = field(default_factory=set)
    records: dict = field(
        default_factory=lambda: {
            "shapes": Counter(),
            "labels": Counter(),
            "instances": Counter(),
        }
    )
    cost: int = 0
    problem: str = ""


class Source:
    """Each file has an isolated layout. Never read a second file into the first."""

    def __init__(self, path, limit):
        self.path = Path(path)
        self.layout = db.Layout()
        options = db.LoadLayoutOptions()
        options.properties_enabled = options.text_enabled = True
        options.oasis_read_all_properties = True
        self.layout.read(str(self.path), options)
        if not self.layout.cells():
            raise ValueError(f"No cells in {self.path.name}")
        self.dbu = self.layout.dbu
        if not isfinite(self.dbu) or self.dbu <= 0:
            raise ValueError(f"Invalid database unit in {self.path.name}")
        self.layers = {}
        self.cells = {}
        for index in self.layout.layer_indexes():
            info = self.layout.get_info(index)
            key = (info.layer, info.datatype)
            if min(key) < 0 or key in self.layers:
                raise ValueError(f"{self.path.name} requires unique numeric layers and datatypes")
            self.layers[key] = index

        for index in self.layout.each_cell_bottom_up():
            native = self.layout.cell(index)
            if native.name in self.cells:
                raise ValueError(f"Duplicate definition of {native.name!r} in {self.path.name}")
            cell = self.cells[native.name] = Cell(native)
            try:
                self._inspect(cell, limit)
            except ValueError as exc:
                cell.problem = f"{native.name}: {exc}"

    def _inspect(self, cell, limit):
        obj = cell.native
        if obj.is_ghost_cell():
            raise ValueError("reference has no definition in this file")
        # OASIS readers can expose this byte offset as a cell property.
        properties = obj.properties()
        properties.pop("S_CELL_OFFSET", None)
        cell.records["cell properties"] = freeze(properties)
        cell.records["cell metadata"] = Counter(
            (meta.name, freeze(meta.value)) for meta in obj.each_meta_info()
        )

        for ref in obj.each_inst():
            name = ref.cell.name
            child = self.cells[name]
            if child.problem:
                cell.problem = child.problem
                return
            if ref.is_complex():
                raise ValueError("magnified or non-orthogonal placement")
            cell.children.add(name)
            cell.layers.update(child.layers)
            cell.cost += ref.size() * (1 + child.cost)
            if cell.cost > limit:
                raise ValueError(f"expanded instance and shape count exceeds {limit}")
            # An OASIS repetition and a GDS AREF may order the same axes differently.
            axes = tuple(
                sorted((n, v.x, v.y) for n, v in ((ref.na, ref.a), (ref.nb, ref.b)) if n > 1)
            )
            placement = (name, freeze(ref.cplx_trans), axes, freeze(ref.properties()))
            cell.records["instances"][placement] += 1

        for layer, index in self.layers.items():
            shapes = obj.shapes(index)
            if shapes.is_empty():
                continue
            cell.cost += shapes.size()
            if cell.cost > limit:
                raise ValueError(f"expanded instance and shape count exceeds {limit}")
            for shape in shapes.each():
                props = freeze(shape.properties())
                if shape.is_text():
                    cell.records["labels"][layer, shape.text, props] += 1
                    continue
                if shape.is_box():
                    geom = shape.box
                elif shape.is_polygon():
                    geom = shape.polygon
                elif shape.is_path():
                    geom = shape.path
                else:
                    raise ValueError("unsupported shape kind")
                cell.layers.add(layer)
                cell.records["shapes"][layer, type(geom), geom, props] += 1

    def region(self, cell, layer):
        if layer not in cell.layers:
            return db.Region()
        return db.Region(cell.native.begin_shapes_rec(self.layers[layer])).merged()


def differences(a, b, name):
    """Visit each common definition once, so a changed child is visible at its parent."""
    seen = set()
    todo = [name]
    changes = []
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        left, right = a.cells[key], b.cells[key]
        todo.extend(sorted(left.children & right.children))
        fields = [f for f in left.records if left.records[f] != right.records[f]]
        if fields:
            change = {"cell": key, "fields": fields}
            if "labels" in fields:
                l, r = left.records["labels"], right.records["labels"]
                change["label_examples"] = [
                    [f"{layer[0]}/{layer[1]}  {t.to_s()}" for layer, t, _ in list(diff)[:3]]
                    for diff in (l - r, r - l)
                ]
            changes.append(change)
    return changes


def geometry(left, right, budget):
    """Report area exactly in half DBU². Only the optional illustration is bounded."""
    xor = left ^ right
    box = xor.bbox()
    row = {
        "xor_nonempty": not xor.is_empty(),
        "xor_area2_dbu": sum(p.area2() for p in xor.each()),
        "xor_bbox_dbu": None if box.empty() else [box.left, box.bottom, box.right, box.top],
    }
    points = 0
    contours = []
    for region in (left, right, xor):
        paths = []
        for p in region.each():
            points += p.num_points()
            if points > min(6000, budget[0]):
                return row
            for contour in [p.each_point_hull()] + [p.each_point_hole(i) for i in range(p.holes())]:
                paths.append([[point.x, point.y] for point in contour])
        contours.append(paths)
    budget[0] -= points
    row["paths_dbu"] = contours
    return row


def compare(a, b, name, budget):
    l, r = a.cells[name], b.cells[name]
    if a.dbu != b.dbu:
        return {"state": "unresolved", "reason": "Database units differ. No resampling performed."}
    if l.problem or r.problem:
        return {"state": "unresolved", "reason": l.problem or r.problem}
    changes = differences(a, b, name)
    layers = []
    for layer in sorted(l.layers | r.layers):
        geometry_row = geometry(a.region(l, layer), b.region(r, layer), budget)
        layers.append({"layer": f"{layer[0]}/{layer[1]}", **geometry_row})
    state = "records_changed" if changes else "same_records"
    if any(layer["xor_nonempty"] for layer in layers):
        state = "mask_changed"
    return {"state": state, "changes": changes, "layers": layers}


def scan(paths, *, limit=100_000):
    """Return a JSON-compatible report, comparing every pair of files sharing each name."""
    paths = [Path(p) for p in paths]
    if len(paths) < 2 or len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("Supply at least two different input files, each once")
    if limit < 1:
        raise ValueError("The expansion limit must be positive")
    sources = [Source(path, limit) for path in paths]
    names = defaultdict(list)
    for index, source in enumerate(sources):
        for name in source.cells:
            names[name].append(index)

    budget = [80_000]
    rows = []
    for name in sorted(names):
        for i, j in combinations(names[name], 2):
            result = compare(sources[i], sources[j], name, budget)
            rows.append({"name": name, "files": [i, j], **result})
    rank = {"mask_changed": 0, "records_changed": 1, "unresolved": 2, "same_records": 3}
    rows.sort(key=lambda row: rank[row["state"]])
    return {
        "schema": 1,
        "synthetic": False,
        "klayout": db.__version__,
        "limit": limit,
        "files": [{"file": s.path.name, "dbu_um": s.dbu, "cells": len(s.cells)} for s in sources],
        "pairs": rows,
    }
