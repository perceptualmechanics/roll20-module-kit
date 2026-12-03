"""A module: a folder with module.json and its Markdown sources. build() makes everything the kit sends to Roll20.

    payload.json              every handout's notes and every character's bio, AC, HP and token image, with the sources'
                              fingerprints (lifted from the source's sync.py)
    <command>_build.js        the builder Mod script (lifted from the source's gen_build.py)
    <command>_encounters.js   the encounter Mod script (lifted from the source's encounter helpers)

Every name, page, campaign and path lives in module.json; nothing here knows any particular adventure.
A value the build needs that a source no longer gives stops the build and names the file (as the source's gen_mods did).
"""
import datetime
import hashlib
import json
import os
import re

from . import mdhtml, modjs

PLACEHOLDER = 'UPLOAD:'     # an image not uploaded yet: "UPLOAD:maps/x.png" names the file to upload
UPLOADED = r'^https://files\.d20\.io/images/'   # Roll20 takes only its own library's images for tokens and avatars: the
                                                # builder Mod script, the plan and the check all use this one test


def uploaded(url):
    return bool(re.match(UPLOADED, url or ''))


class BuildError(SystemExit):
    pass


def sha256_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def sha256_file(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


class Module:
    def __init__(self, folder):
        self.dir = os.path.abspath(folder)
        path = os.path.join(self.dir, 'module.json')
        if not os.path.exists(path):
            raise BuildError('no module.json in %s (make one with: python3 kit.py new <folder>)' % folder)
        with open(path, encoding='utf-8') as f:
            self.cfg = json.load(f)
        c = self.cfg
        for k in ('title', 'command', 'gm_script'):
            if k not in c:
                raise BuildError('module.json is missing "%s"' % k)
        if not re.fullmatch(r'[a-z][a-z0-9]*', c['command']):
            raise BuildError('module.json "command" must be lower-case letters and digits (it becomes !%s-build)' % c['command'])
        self.out = os.path.join(self.dir, c.get('out', 'out'))
        self.used = set()   # source files read, relative to the module folder

    # ---------- reading sources ----------
    def read(self, rel):
        path = os.path.join(self.dir, rel)
        if not os.path.exists(path):
            raise BuildError('%s: file not found (named in module.json)' % rel)
        self.used.add(rel)
        with open(path, encoding='utf-8') as f:
            return f.read()

    def section(self, rel, heading):
        """The text under a heading ("### The Wisps") up to the next heading of the same or a higher level."""
        text = self.read(rel)
        level = len(heading) - len(heading.lstrip('#'))
        m = re.search(r'(?m)^' + re.escape(heading) + r' *\n(.*?)(?=^#{1,%d} |\Z)' % level, text, re.S)
        if not m:
            raise BuildError('%s no longer has the heading %r (module.json names it)' % (rel, heading))
        return m.group(1).strip() + '\n'

    def image(self, key):
        imgs = self.cfg.get('images', {})
        if key not in imgs:
            raise BuildError('module.json "images" has no key %r' % key)
        v = imgs[key]
        if v.startswith(PLACEHOLDER) or v.startswith('http'):
            return v
        return self.cfg.get('image_base', 'https://files.d20.io/images/') + v

    def not_uploaded(self):
        return sorted(k for k in self.cfg.get('images', {}) if not uploaded(self.image(k)))

    # ---------- the pieces ----------
    def handouts(self):
        c = self.cfg
        g = c['gm_script']
        out = [{'name': g['name'], 'notes': mdhtml.markdown(self.read(g['source'])), 'players': False}]
        for h in c.get('handouts', []):
            md = self.section(h['source'], h['section']) if h.get('section') else self.read(h['source'])
            out.append({'name': h['name'], 'notes': mdhtml.markdown(md), 'players': bool(h.get('players'))})
        return out

    def pcs(self):
        """Each PC from its Markdown sheet: '## Who: what' heading, **AC** n, **Hit Points** n (lifted from gen_build)."""
        out = []
        for p in self.cfg.get('pcs', []):
            md = self.read(p['source'])
            head = re.search(r'^## (.+)$', md, re.M)
            ac = re.search(r'\*\*AC\*\* (\d+)', md)
            hp = re.search(r'\*\*Hit Points\*\* (\d+)', md)
            for what, m in (('a "## Name: class" heading', head), ('"**AC** <number>"', ac), ('"**Hit Points** <number>"', hp)):
                if not m:
                    raise BuildError('%s no longer has %s' % (p['source'], what))
            who, _, rest = head.group(1).partition(': ')                 # "Who: Class 3 (Sub)" -> "Who (Class 3, Sub)"
            sub = re.fullmatch(r'(.+?) \((.+)\)', rest)
            rest = '%s, %s' % sub.groups() if sub else rest
            name = p.get('name') or ('%s (%s)' % (who, rest) if rest else who)
            body = re.sub(r'^## .+\n', '', md, count=1, flags=re.M).lstrip('\n')
            out.append({'key': p.get('key', re.sub(r'\W+', '_', who.lower()).strip('_')), 'name': name, 'token': who,
                        'bio': mdhtml.markdown(body), 'hp': int(hp.group(1)), 'ac': int(ac.group(1)),
                        'image_key': p['image'], 'image': self.image(p['image']), 'pc': True})
        return out

    def npc_bio(self, n):
        return '<p><b>AC %s, HP %s</b></p><p>%s</p>%s' % (n['ac'], n['hp'], n['note'], self.cfg.get('npc_note', ''))

    def npcs(self):
        out = []
        for key, n in self.cfg.get('npcs', {}).items():
            out.append({'key': key, 'name': n['name'], 'token': n['name'], 'bio': self.npc_bio(n), 'hp': n['hp'], 'ac': n['ac'],
                        'image_key': n['image'], 'image': self.image(n['image']), 'pc': False})
        return out

    def validate(self):
        c = self.cfg
        pages = {p['name'] for p in c.get('pages', [])}
        npcs = c.get('npcs', {})
        for p in c.get('pages', []):
            self.image(p['image'])
            for t in p.get('tokens', []):
                if t[0] not in npcs:
                    raise BuildError('page %r places %r, which is not in "npcs"' % (p['name'], t[0]))
        if c.get('player_page') and c['player_page'] not in pages:
            raise BuildError('"player_page" %r is not one of the pages' % c['player_page'])
        names = [e.get('reveal') for e in c.get('encounters', []) if e.get('reveal')]
        for e in c.get('encounters', []):
            if e['page'] not in pages:
                raise BuildError('an encounter is on page %r, which is not one of the pages' % e['page'])
        for r in names:
            if not any(n['name'].startswith(r) for n in npcs.values()):
                raise BuildError('an encounter reveals %r, but no NPC name starts with it' % r)

    # ---------- the outputs ----------
    def payload(self, made=True):
        self.used = set()
        self.validate()
        chars = self.pcs() + self.npcs()
        p = {'kit_payload': 1, 'module': self.cfg['title'], 'command': self.cfg['command'], 'campaign': self.cfg.get('campaign')}
        if made:
            p['made'] = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
        p['handouts'] = self.handouts()
        p['characters'] = chars
        p['sources'] = {rel: sha256_file(os.path.join(self.dir, rel)) for rel in sorted(self.used | {'module.json'})}
        return p

    def mod_scripts(self):
        c = self.cfg
        cmd, title = c['command'], c['title']
        handouts = self.handouts()
        chars = self.pcs()
        img = {k: self.image(k) for k in c.get('images', {})}
        npc = {k: dict(v, size=v.get('size', 1), bio=self.npc_bio(v)) for k, v in c.get('npcs', {}).items()}   # one bio template: the payload's
        build = modjs.script(
            '// %s: one-time builder (made by the Roll20 module kit from module.json; rebuild, then reinstall).\n'
            '// Type !%s-build in chat as GM. Safe to run more than once: it skips what is built. !%s-refresh rewrites notes and bios.'
            % (title, cmd, cmd),
            dict(UPLOADED=UPLOADED, TITLE=title, CMD=cmd, IMG=img, NPC=npc, PAGES=c.get('pages', []), PCS=chars,
                 HANDOUTS=handouts, PLAYER_PAGE=c.get('player_page', '')),
            modjs.BUILD)
        enc = modjs.script(
            '// %s: encounter helpers (made by the Roll20 module kit from module.json; rebuild, then reinstall).\n'
            '// Type !%s in chat as GM for a menu.' % (title, cmd),
            dict(TITLE=title, CMD=cmd, ENC=c.get('encounters', [])),
            modjs.ENCOUNTERS)
        return {'%s_build.js' % cmd: build, '%s_encounters.js' % cmd: enc}

    def build(self):
        """Write out/payload.json and the Mod scripts. Returns the payload."""
        p = self.payload()
        os.makedirs(self.out, exist_ok=True)
        with open(os.path.join(self.out, 'payload.json'), 'w', encoding='utf-8') as f:
            json.dump(p, f, indent=1, ensure_ascii=False)
            f.write('\n')
        for name, text in self.mod_scripts().items():
            with open(os.path.join(self.out, name), 'w', encoding='utf-8') as f:
                f.write(text)
        return p
