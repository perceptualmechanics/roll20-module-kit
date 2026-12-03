"""The outputs against their sources (lifted from the source's roll20check.py).

  payload.json             equal to what build() makes now from module.json and the Markdown (the `made` time aside),
                           item by item; and its recorded source fingerprints are the sources' fingerprints now
  <command>_build.js,      equal to what build() makes now
  <command>_encounters.js

What no check here can see: what the live campaign holds. A payload that is current here can still be unapplied there;
the plan / apply / verify steps cover that.
Rows are (status, file, detail); status FRESH, STALE, MISSING or ERROR. Exit 0 when all FRESH, 1 when any is not, 2 on ERROR.
"""
import json
import os

from .module import Module, sha256_file


def check(folder):
    rows = []
    try:
        m = Module(folder)
        fresh = m.payload(made=False)
        mods = m.mod_scripts()
    except SystemExit as ex:
        return [('ERROR', 'module.json', str(ex))]
    path = os.path.join(m.out, 'payload.json')
    if not os.path.exists(path):
        rows.append(('MISSING', 'payload.json', 'run: python3 kit.py build ' + os.path.relpath(m.dir)))
    else:
        with open(path, encoding='utf-8') as f:
            disk = json.load(f)
        diffs = []
        dh = {h['name']: h for h in disk.get('handouts', [])}
        for h in fresh['handouts']:
            o = dh.get(h['name'])
            if not o:
                diffs.append('handout %r missing' % h['name'])
            elif o != h:
                diffs.append('handout %r' % h['name'])
        for n in set(dh) - {h['name'] for h in fresh['handouts']}:
            diffs.append('handout %r is in the payload but no longer in module.json' % n)
        dc = {c['key']: c for c in disk.get('characters', [])}
        for c in fresh['characters']:
            o = dc.get(c['key'])
            if not o:
                diffs.append('character %r missing' % c['name'])
                continue
            for k in ('name', 'token', 'bio', 'hp', 'ac', 'image_key', 'image', 'pc'):
                if o.get(k) != c.get(k):
                    diffs.append('%s %s%s' % (c['key'], k, '' if k == 'bio' else ' %r -> %r' % (o.get(k), c.get(k))))
        for k in set(dc) - {c['key'] for c in fresh['characters']}:
            diffs.append('character %r is in the payload but no longer in module.json' % k)
        for k in ('module', 'command', 'campaign'):
            if disk.get(k) != fresh.get(k):
                diffs.append('%s %r -> %r' % (k, disk.get(k), fresh.get(k)))
        moved = [rel for rel, h in fresh['sources'].items() if disk.get('sources', {}).get(rel) != h]
        if diffs:
            rows.append(('STALE', 'payload.json', 'differs from a build now: ' + '; '.join(diffs[:8])
                         + (' (+%d more)' % (len(diffs) - 8) if len(diffs) > 8 else '') + '. Rebuild, then plan and apply.'))
        elif moved:
            rows.append(('STALE', 'payload.json', 'content is current but its recorded sources are old (%s): rebuild so the record is true'
                         % ', '.join(moved)))
        else:
            rows.append(('FRESH', 'payload.json', 'equal to a build now from module.json and the Markdown'))
    for name, text in sorted(mods.items()):
        p = os.path.join(m.out, name)
        if not os.path.exists(p):
            rows.append(('MISSING', name, 'run: python3 kit.py build'))
            continue
        with open(p, encoding='utf-8') as f:
            disk = f.read()
        if disk == text:
            rows.append(('FRESH', name, 'equal to a build now'))
            continue
        la, lb = disk.splitlines(), text.splitlines()
        i = next((k for k, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
        rows.append(('STALE', name, 'differs from a build now (line %d): rebuild, then reinstall the Mod script' % (i + 1)))
    for key in m.not_uploaded():
        rows.append(('NOTE', 'images', '%r is not uploaded yet (%s)' % (key, m.cfg['images'][key])))
    return rows


def exit_code(rows):
    if any(r[0] == 'ERROR' for r in rows):
        return 2
    return 1 if any(r[0] in ('STALE', 'MISSING') for r in rows) else 0


__all__ = ['check', 'exit_code', 'sha256_file']
