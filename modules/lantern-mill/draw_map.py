#!/usr/bin/env python3
"""Draw the sample's one map, maps/mill_yard_20x14.png (20 x 14 squares at 70 px), with the kit's standard-library painter.

    python3 modules/lantern-mill/draw_map.py

Coordinates are in squares from the top-left corner. The walls, door and GM notes on the Roll20 page come from
module.json's page entry and match this drawing.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from r20kit.pngmap import Canvas  # noqa: E402

GRASS, GRASS_D = (86, 118, 64), (74, 104, 54)
WATER, WATER_D = (52, 92, 128), (40, 76, 110)
STONE, FLOOR, LOFT = (150, 142, 126), (122, 92, 62), (100, 74, 50)
PATH, WOOD, GRID = (170, 150, 110), (82, 56, 34), (38, 44, 34)


def draw():
    c = Canvas(20, 14, GRASS)
    for x, y in ((9, 1), (3, 9), (8, 12), (16, 2), (10, 8)):        # darker tufts so the yard isn't flat
        c.disc(x + 0.5, y + 0.5, 0.7, GRASS_D)
    c.rect(0, 0, 7, 6, WATER)                                         # the millpond
    c.rect(0.4, 0.4, 6.6, 5.6, WATER_D)
    c.rect(0.8, 0.8, 6.2, 5.2, WATER)
    c.rect(7, 4, 15, 5, WATER)                                        # the millrace to the wheel
    c.rect(1, 9, 12, 10, PATH)                                       # the path from the lane to the door
    c.rect(12, 6, 19, 12, STONE)                                      # the mill: stone walls, wooden floor
    c.rect(12.3, 6.3, 18.7, 11.7, FLOOR)
    c.rect(16.5, 6.3, 18.7, 9.0, LOFT)                                # under the loft
    c.rect(11.9, 9, 12.4, 10, WOOD)                                   # the door
    c.disc(15.5, 4.5, 1.2, WOOD, inner=0.8)                           # the waterwheel
    c.rect(15.4, 3.3, 15.6, 5.7, WOOD)
    c.rect(14.3, 4.4, 16.7, 4.6, WOOD)
    c.grid(GRID)
    return c


if __name__ == '__main__':
    out = os.path.join(HERE, 'maps', 'mill_yard_20x14.png')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    draw().save(out)
    print('wrote', os.path.relpath(out), os.path.getsize(out), 'bytes')
