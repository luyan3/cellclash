"""Generate a pair of layouts like the rectangle/circle example in gdsfactory #4799."""

import sys
from pathlib import Path

import gdsfactory as gf

gf.gpdk.PDK.activate()
out = Path(sys.argv[1])
out.mkdir(exist_ok=False)

for name, rectangles, circles in [("first", 3, 5), ("second", 8, 4)]:
    chip = gf.Component(name)
    for count, device, y in [
        (rectangles, gf.c.rectangle(size=(100, 100)), 0),
        (circles, gf.c.circle(radius=50), -150),
    ]:
        for i in range(count):
            (chip << device).move((i * 150, y))
    chip.write_gds(out / f"{name}.gds")
