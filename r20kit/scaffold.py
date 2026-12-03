"""python3 kit.py new: a starter module that builds as it stands."""
import json
import os

ADVENTURE = """# {title}

## Scene 1: The Opening

Write the scene here. Everything in this file becomes the GM script handout.

## Scene 2: The Fight

### The Foes

A short note on what the foes want. A handout can quote just this section (see module.json).
"""

PC = """## Ash Morrow: Fighter 1

**AC** 16 · **Hit Points** 12 · **Speed** 30 ft.

A line or two about who Ash is, what they want and what they carry.
"""


def new(folder, title, command):
    if os.path.exists(os.path.join(folder, 'module.json')):
        raise SystemExit('%s already has a module.json' % folder)
    os.makedirs(os.path.join(folder, 'characters'), exist_ok=True)
    cfg = {
        'kit_module': 1, 'title': title, 'command': command, 'campaign': None,
        'image_base': 'https://files.d20.io/images/',
        'images': {'map1': 'UPLOAD:maps/map1.png', 'pc_ash': 'UPLOAD:tokens/pc_ash.png', 'foe': 'UPLOAD:tokens/foe.png'},
        'gm_script': {'name': 'GM: %s (script)' % title, 'source': 'adventure.md'},
        'handouts': [{'name': 'GM: The Foes', 'source': 'adventure.md', 'section': '### The Foes', 'players': False}],
        'pcs': [{'source': 'characters/ash.md', 'image': 'pc_ash'}],
        'npc_note': '',
        'npcs': {'foe': {'name': 'Foe', 'image': 'foe', 'ac': 12, 'hp': 9, 'size': 1, 'note': 'What it does in a fight.'}},
        'pages': [{'name': '1 · The Fight', 'image': 'map1', 'width': 20, 'height': 14,
                   'tokens': [['foe', 10, 4, 'gmlayer']], 'start': [2, 10, 6, 13], 'pc_spots': [[3, 11]]}],
        'player_page': '1 · The Fight',
        'encounters': [{'page': '1 · The Fight', 'round': 2, 'reveal': 'Foe', 'initiative': 1, 'say': 'They arrive.', 'gm': ''}],
    }
    with open(os.path.join(folder, 'module.json'), 'w', encoding='utf-8') as f:
        json.dump(cfg, f, indent=1, ensure_ascii=False)
        f.write('\n')
    with open(os.path.join(folder, 'adventure.md'), 'w', encoding='utf-8') as f:
        f.write(ADVENTURE.format(title=title))
    with open(os.path.join(folder, 'characters', 'ash.md'), 'w', encoding='utf-8') as f:
        f.write(PC)
