# CellClash

[Inspect the interactive example](https://luyan3.github.io/cellclash/) · [GDSFactory ring rows](https://luyan3.github.io/cellclash/rings/) · [中文说明](#中文说明)

Two teams send you layouts with a cell named `COUPLER`. One has a 180 nm gap, the other 220 nm. A second shared name, `FIBRE_PORT`, covers exactly the same area in both files, but its label changes from `IN` to `OUT`.

CellClash reads each GDSII or OASIS file into a separate KLayout database. For every repeated cell name it reports **where the polygon coverage differs** and **which definitions changed**, including changes inherited from child cells. It leaves both layouts untouched.

## Try it

In a fresh Python 3.10+ environment, install from this checkout and run the synthetic example.

```sh
python -m pip install .
cellclash demo -o example
```

Open `example/index.html` directly in a browser. Select **COUPLER**, choose **XOR** and zoom to **12×**. The two 40 nm strips mark the opposite edges of the displaced bus. Each strip is 16 µm long, giving 1.28 µm² total. Select **COUPLER_ARRAY** to see how the same change propagates through three instances.

| Shared name | Observation in the synthetic files |
| --- | --- |
| COUPLER | The bus moves down by 40 nm on layer 1/0 |
| COUPLER_ARRAY | The array placements match. The child change contributes 3.84 µm² of XOR |
| FIBRE_PORT | The XOR is empty. Text on 68/0 changes |
| HEATER | One rectangle becomes two touching rectangles |
| RING, THROUGH | Supported records match across the 1 nm GDSII and OASIS files |
| THROUGH against coarse.gds | Two comparisons remain unresolved because one file has a 2 nm grid |

The demo creates three synthetic inputs in a **new** directory and then reads them back. The eight comparisons cover six distinct names. A name present in three files produces all three pairs.

## Check your files

```sh
cellclash scan die.gds reticle.oas -o review
cellclash scan die.gds reticle.oas vendor.gds --limit 50000
```

Without `-o`, the command prints a summary. With `-o`, it also writes `index.html` and `report.json` into a new directory. Existing directories are refused. The expansion limit counts instances and shapes per cell, including repeated children. A high limit can take substantial memory.

| State | Meaning | Scan exit code |
| --- | --- | ---: |
| `same_records` | The compared records match and the polygon XOR is empty | 0 |
| `records_changed` | Empty polygon XOR with differences in definitions, instances, labels or properties | 1 |
| `mask_changed` | Nonempty XOR on at least one numeric layer/datatype | 1 |
| `unresolved` | At least one comparison was skipped, with a reason | 2 |

The highest applicable exit code wins. No shared names gives 0. Invalid input or an output error also gives 2, with a message on stderr. The separate `demo` command returns 0 when it successfully produces its intentionally mixed example.

```python
from cellclash import scan

report = scan(["die.gds", "reticle.oas"])
for pair in report["pairs"]:
    print(pair["name"], pair["state"], pair.get("reason", ""))
```

JSON file indices start at zero. Displayed file numbers start at one. For a resolved pair, multiply `xor_area2_dbu` by `dbu_um ** 2 / 2` to obtain µm², preserving half-grid-square triangles. The bounding box is `[left, bottom, right, top]` in the shared cell's local database units (DBU). Example label positions use the named definition's local DBU.

## Why inspect names before assembly?

The original [gdsfactory question about reused cells](https://github.com/gdsfactory/gdsfactory/discussions/4799) and [an earlier example](https://github.com/gdsfactory/gdsfactory/discussions/3523) ask how to keep one definition for common cells. The [KLayout discussion](https://klayout.de/forum/discussion/2414/merging-multiple-gds-containing-the-same-cell-name) explains the risk when two unrelated subcells share a name.

KLayout's [conflict policies](https://www.klayout.de/doc/code/class_LoadLayoutOptions%2B%2BCellConflictResolution.html) determine how collisions are handled during import. In a separate in-memory [control test](tests/test_compare.py) on KLayout 0.30.14, reading the 180 nm file before the 220 nm file with `SkipNewCell` kept just the first `IN` label. `RenameCell` kept both labels and both coupler definitions.

KLayout's [Diff and XOR](https://www.klayout.de/forum/discussion/1307/compare-text-record-of-two-gds-files-using-klayout) compare different aspects of a layout. [gds2util](https://github.com/KoheiUchi/gds2util/blob/main/doc/check_reference_FORMAT.md) also checks references and shared-name geometry. CellClash puts the structural findings, layer XOR and text examples side by side for each name across multiple files.

To reproduce the rectangle/circle case with gdsfactory, use an environment with this project installed and run

```sh
python -m pip install gdsfactory==9.51.0
python examples/gdsfactory_pair.py shapes
cellclash scan shapes/first.gds shapes/second.gds -o inspection
```

The top cells use different instance counts. With gdsfactory 9.51.0 and KLayout 0.30.14 the shared circle and rectangle both returned `same_records`.

In a fresh process run `python examples/assemble_pair.py shapes` to place the second layout twice. This [two-file example](examples/assemble_pair.py) reads each file once with `register_cells=False` and keeps kfactory's merge check enabled. On kfactory 3.0.4, reading the second file again can still produce a pin metadata conflict. The example checks the two shared definitions before assembly, then reopens the output and checks all eight shared-name pairs across the three files. Use this script only with the generated shapes. The CLI itself never writes a layout.

## Two dies, one ring row

In the [interactive report](https://luyan3.github.io/cellclash/rings/), choose **XOR** on `RING_ROW`. The outer rings disappear. Only the middle ring has a different coupling gap, 180 nm in A and 220 nm in B.

The two synthetic GDS files have distinct top cells, `DIE_180` and `DIE_220`. Each references a user-named cell called `RING_ROW`. Seven other shared names match. KLayout's `SkipNewCell` keeps the first row it encounters, so the second die inherits a different ring. Reversing the order switches the affected die.

| Read order | DIE_180 XOR vs original | DIE_220 XOR vs original |
| --- | ---: | ---: |
| A, then B | 0 µm² | 2.23992 µm² |
| B, then A | 2.23992 µm² | 0 µm² |

These are polygon differences on layer 1/0 at 1 nm DBU. To reproduce both reads, run the [example](examples/ring_row.py) as a separate process in a fresh Python 3.12 environment from the checkout.

```sh
python -m pip install . gdsfactory==9.51.0 kfactory==3.0.4 klayout==0.30.14
python examples/ring_row.py rings
```

Open `rings/index.html` for the collision. In `rings/unique/` the script repeats both reads after naming the two rows `RING_ROW_180` and `RING_ROW_220`. Both dies now have empty XOR against their own inputs in either read order. The other seven shared definitions still match.

The script clears the GDSFactory cache between exports and runs its control merges in separate in-memory layouts. For a parameter sweep, give the row a name that reflects every relevant setting or let a parameterized `@gf.cell` generate one. Inspect shared definitions before relying on a name-based import policy.

## Scope

- Start with trusted, valid GDSII/OASIS streams. Matching is case-sensitive across all cell definitions visible after reading, including unreferenced cells. The tool cannot recover distinctions already lost during export or parsing.
- For each shared cell, compare KLayout's boxes, polygons, paths, texts, placements, repetition vectors, supported properties and cell metadata. Ignore record ordering and the storage offset `S_CELL_OFFSET`. Axis order within a regular array is normalized. Changed child names appear as placement changes. For same-name children the report visits the common definitions recursively.
- Polygon coverage uses KLayout regions on each numeric layer/datatype, including non-fabrication layers. Overlaps merge. Text is checked separately. Paths follow KLayout polygonization and integer-grid rounding. The drawn preview is illustrative. A layer over 6,000 vertices or beyond the report's 80,000-vertex drawing budget keeps its numerical result without a preview.
- Different DBU, unresolved references, magnification, non-orthogonal instances, unsupported property values and comparisons over the expansion limit (default 100,000) are left unresolved. Unreadable layouts or ambiguous layer identifiers stop the scan. The expansion guard does not bound file parsing, vertex count or total work across many shared cells.
- File-level metadata, layer names, PDK semantics, manufacturing rules and circuit connectivity are outside the comparison. **A matching result never certifies interchangeability.** CellClash does not rename, merge or repair cells.
- Reports work offline. Their JSON and HTML can contain sensitive geometry, cell names and text. Keep both with your design files.

## Tests

```sh
python -m pip install ".[test]"
python -m pytest
```

## 中文说明

[GDSFactory 微环阵列示例](https://luyan3.github.io/cellclash/rings/)里，两份 GDS 用不同的顶层名称，却共用名为 `RING_ROW` 的子单元。中间微环的耦合间隙分别为 180 nm 和 220 nm。选择 **XOR** 和 **4×** 可定位差异。用 `SkipNewCell` 合并时，两个芯片都会采用先读入的那一行。按[复现步骤](#two-dies-one-ring-row)运行脚本后，`rings/unique/` 中还有一组对照。名称分别改为 `RING_ROW_180` 和 `RING_ROW_220` 后，两种读取顺序下的版图都与原始图形重合。

合并不同来源的 GDSII 或 OASIS 文件前，可以先检查同名子单元。程序用 KLayout 分别读取每份版图，逐层比较图形覆盖范围，同时检查标签、引用关系和子单元变动。输入文件保持原样。

在仓库根目录运行 `python -m pip install .`，然后用 `cellclash demo -o example` 生成模拟版图。打开 `example/index.html`，选择 COUPLER、XOR 和 12×，可以看到总线波导移动 40 nm 后留下的两条窄带。再看 FIBRE_PORT，两边图形完全重合，端口文字却从 IN 变成 OUT。

检查自己的文件可运行 `cellclash scan a.gds b.oas -o review`，输出目录须为新目录。数据库单位不同或坐标变换超出支持范围时，报告会注明无法判定。同名检查不能替代工艺验证或电路核查。离线报告包含版图细节和标签，请妥善保管。

[MIT](LICENSE) © 2026 luyan3
