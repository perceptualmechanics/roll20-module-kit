#!/usr/bin/env python3
"""Draw the sample's five placeholder tokens, tokens/<key>.png (280 px, four times Roll20's 70 px square), with the kit's
standard-library painter.

    python3 modules/lantern-mill/draw_tokens.py

Each character is a ring in a colour of its own with its initial in a 5 x 7 block letter; the wisp is a lantern flame.
The keys are the ones module.json's "images" names. Upload them to your Roll20 library with the map and put each
library path in "images".
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from r20kit.pngmap import Canvas  # noqa: E402

PX = 280
BG, INK = (24, 24, 28), (245, 240, 228)
LETTERS = {     # 5 x 7, '#' filled
    'C': ['.###.', '#...#', '#....', '#....', '#....', '#...#', '.###.'],
    'T': ['#####', '..#..', '..#..', '..#..', '..#..', '..#..', '..#..'],
    'I': ['.###.', '..#..', '..#..', '..#..', '..#..', '..#..', '.###.'],
    'O': ['.###.', '#...#', '#...#', '#...#', '#...#', '#...#', '.###.'],
}
CELL = 0.07     # a letter cell, in squares: the letter is 0.35 x 0.49 of the token, centred
PEOPLE = {      # key: (ring, fill, letter, letter colour)
    'pc_corla': ((70, 140, 70), (36, 68, 36), 'C', INK),        # the ranger: forest green
    'pc_tobin': ((214, 178, 86), (92, 74, 38), 'T', INK),       # the cleric: gold
    'pc_isolde': ((120, 98, 204), (48, 38, 92), 'I', INK),      # the wizard: violet
    'odo': ((150, 108, 66), (222, 212, 190), 'O', (82, 56, 34)),   # the miller: flour and wood
}
FLAME = [(0.46, (70, 34, 12)), (0.36, (196, 86, 20)), (0.26, (248, 164, 40)), (0.14, (255, 236, 168))]


def person(ring, fill, letter, ink):
    c = Canvas(1, 1, BG, px=PX)
    c.disc(0.5, 0.5, 0.47, ring)
    c.disc(0.5, 0.5, 0.40, fill)
    x0, y0 = 0.5 - 2.5 * CELL, 0.5 - 3.5 * CELL
    for row, line in enumerate(LETTERS[letter]):
        for col, ch in enumerate(line):
            if ch == '#':
                c.rect(x0 + col * CELL, y0 + row * CELL, x0 + (col + 1) * CELL, y0 + (row + 1) * CELL, ink)
    return c


def wisp():
    c = Canvas(1, 1, BG, px=PX)
    for r, rgb in FLAME:            # a glow: each disc a little higher than the last, as a flame leans up
        c.disc(0.5, 0.56 - (0.46 - r) * 0.4, r, rgb)
    return c


def draw():
    tokens = {k: person(*v) for k, v in PEOPLE.items()}
    tokens['wisp'] = wisp()
    return tokens


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'tokens'), exist_ok=True)
    for key, canvas in draw().items():
        out = os.path.join(HERE, 'tokens', key + '.png')
        canvas.save(out)
        print('wrote', os.path.relpath(out), os.path.getsize(out), 'bytes')
