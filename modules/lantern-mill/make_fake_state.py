#!/usr/bin/env python3
"""Write fake_state.json: a pretend campaign where this module was built a while ago, from an older draft.

    python3 modules/lantern-mill/make_fake_state.py

It stands in for what the apply script's snapshot() downloads from a real campaign. Against today's payload it differs
in three texts and two tokens, so the demo's dry run has something to show:
  - the GM script still says "two hours of play" and the door is DC 15;
  - "GM: The Wisps" is missing its last bullet;
  - Corla's bio, default token and placed token still have 24 hit points, and her placed token is down to 19 of them:
    the apply raises its max HP to 27 and leaves the 19, which is the game's.
Every page's NPC tokens and every PC token on the players' page are placed. Everything else is stored exactly as the
payload has it.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from r20kit.module import Module  # noqa: E402

OLDER = {   # item name -> [(text today, text in the older draft)]
    'GM: The Lantern Mill (script)': [('about an hour of play', 'about two hours of play'), ('DC 13 thieves', 'DC 15 thieves')],
    'GM: The Wisps': [('\n<li>If the characters douse all three lanterns in the loft, every wisp still in the yard goes out with a sigh.</li>', '')],
    'Corla Fennick (Ranger 3, Hunter)': [('<strong>Hit Points</strong> 27', '<strong>Hit Points</strong> 24')],
}
OLDER_HP = {'Corla Fennick (Ranger 3, Hunter)': 24}
HURT = {'Corla Fennick (Ranger 3, Hunter)': 19}    # current HP of a placed token, mid-game


def older(name, text):
    for now, then in OLDER.get(name, []):
        if text.count(now) != 1:
            raise SystemExit('make_fake_state: %r no longer contains %r exactly once' % (name, now))
        text = text.replace(now, then)
    return text


def fake_state(payload, cfg):
    st = {'kit_state': 1, 'campaign': payload.get('campaign'), 'taken': '2026-01-01T00:00:00+00:00 (fake)', 'handouts': {}, 'characters': {}}
    for h in payload['handouts']:
        st['handouts'][h['name']] = {'notes': older(h['name'], h['notes'])}
    for c in payload['characters']:
        hp = OLDER_HP.get(c['name'], c['hp'])
        st['characters'][c['name']] = {'bio': older(c['name'], c['bio']), 'avatar': c['image'],
                                       'defaulttoken': {'bar1_value': hp, 'bar1_max': hp, 'bar2_value': c['ac'], 'imgsrc': c['image']}}
    chars = {c['name']: c for c in payload['characters']}
    on = [(pg['name'], cfg['npcs'][t[0]]['name']) for pg in cfg['pages'] for t in pg.get('tokens', [])]
    on += [(cfg['player_page'], pc['name']) for pc in payload['characters'] if pc['name'] not in {n['name'] for n in cfg['npcs'].values()}]
    pages = {pg['name']: 'page-%d' % (i + 1) for i, pg in enumerate(cfg['pages'])}
    st['placed'] = []
    for i, (page, name) in enumerate(on):
        c = chars[name]
        hp = OLDER_HP.get(name, c['hp'])
        st['placed'].append({'page': page, 'page_id': pages[page], 'id': 'token-%d' % (i + 1), 'character': name,
                             'bar1_value': HURT.get(name, hp), 'bar1_max': hp, 'bar2_value': c['ac'], 'imgsrc': c['image']})
    return st


if __name__ == '__main__':
    m = Module(HERE)
    st = fake_state(m.payload(made=False), m.cfg)
    out = os.path.join(HERE, 'fake_state.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(st, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print('wrote', os.path.relpath(out))
