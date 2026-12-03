"""Every test, run with: python3 kit.py test

  TestMarkdown        the standard-library Markdown converter on what handouts use
  TestEdits           the minimal replacements always reach the new text, each `old` unique when applied
  TestSampleEndToEnd  the sample module: generate, check, dry run, simulated apply, verify, and a second dry run that
                      finds nothing left to do
  TestPlants          the planted faults, each caught: a stale section, a replacement that appears twice, a hash
                      mismatch after apply (plus the stale-payload form of a stale section), a stale placed token, a
                      campaign that can't be read, text a Mod script stored URL-encoded, and art that isn't uploaded
  TestApplyJs         js/apply.js itself, in Node against a fake campaign: its snapshot and apply agree with the Python
                      mirror on the sample, it catches the same plants, and it refuses a campaign it can't identify
                      (skipped when Node is not installed)
"""
import copy
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

from r20kit import check, mdhtml, plan as P          # noqa: E402
from r20kit.module import Module, sha256_text        # noqa: E402

SAMPLE = os.path.join(ROOT, 'modules', 'lantern-mill')
NODE = shutil.which('node')
CORLA = 'Corla Fennick (Ranger 3, Hunter)'


def placed(state, name):
    return next(t for t in state['placed'] if t['character'] == name)


UPLOADED = 'https://files.d20.io/images/1/corla/max.png?1'


def without_art(state):
    """The campaign as the builder leaves it when no art is uploaded: no avatars and no token images."""
    st = copy.deepcopy(state)
    for ch in st['characters'].values():
        ch['avatar'] = ''
        if ch.get('defaulttoken'):
            ch['defaulttoken']['imgsrc'] = ''
    for t in st['placed']:
        t['imgsrc'] = ''
    return st


def held(state):
    """What a campaign holds, without when it was read."""
    return {k: state[k] for k in ('handouts', 'characters', 'placed')}


def sample_copy():
    """A throwaway copy of the sample module, built, with its plan made against the fake campaign."""
    tmp = tempfile.mkdtemp(prefix='r20kit-')
    folder = os.path.join(tmp, 'lantern-mill')
    shutil.copytree(SAMPLE, folder, ignore=shutil.ignore_patterns('out', '__pycache__'))
    m = Module(folder)
    payload = m.build()
    state = P.load(os.path.join(folder, 'fake_state.json'))
    return tmp, folder, m, payload, state, P.make_plan(payload, state)


class TestMarkdown(unittest.TestCase):
    def test_blocks(self):
        h = mdhtml.markdown('# T\n\nA **b** and *i* & <x>.\n\n- one\n  - nested\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n> q')
        self.assertIn('<h1>T</h1>', h)
        self.assertIn('<p>A <strong>b</strong> and <em>i</em> &amp; &lt;x&gt;.</p>', h)
        self.assertIn('<li>one\n<ul>\n<li>nested</li>\n</ul>\n</li>', h)
        self.assertIn('<td>1</td>', h)
        self.assertIn('<blockquote>\n<p>q</p>\n</blockquote>', h)

    def test_deterministic(self):
        md = open(os.path.join(SAMPLE, 'adventure.md'), encoding='utf-8').read()
        self.assertEqual(mdhtml.markdown(md), mdhtml.markdown(md))


class TestEdits(unittest.TestCase):
    def test_random(self):
        rnd = random.Random(7)
        words = ['the', 'mill', 'lantern', '<li>', '</li>', 'wisp', 'a', 'pond', '\n', 'DC 13', 'and']
        for _ in range(300):
            old = ' '.join(rnd.choice(words) for _ in range(rnd.randint(0, 80)))
            new = old.split(' ')
            for _ in range(rnd.randint(1, 6)):
                if new and rnd.random() < 0.5:
                    del new[rnd.randrange(len(new))]
                else:
                    new.insert(rnd.randint(0, len(new)), rnd.choice(words))
            new = ' '.join(new)
            edits = P.plan_edits(old, new)
            text, why = P.apply_edits(old, edits)
            self.assertIsNone(why, (old, new, edits))
            self.assertEqual(text, new)

    def test_small(self):
        old = 'x' * 500 + ' DC 15 ' + 'y' * 500
        edits = P.plan_edits(old, old.replace('DC 15', 'DC 13'))
        self.assertEqual(len(edits), 1)
        self.assertLess(len(edits[0]['old']), 60)


class TestSampleEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp, self.folder, self.m, self.payload, self.state, self.plan = sample_copy()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_end_to_end(self):
        self.assertEqual(check.exit_code(check.check(self.folder)), 0)
        statuses = {it['name']: it['status'] for it in self.plan['items']}
        self.assertEqual(sorted(statuses.values()).count('change'), 3)
        store = P.FakeStore(self.state)
        rep = P.simulate(self.plan, store)
        self.assertEqual(P.bad(rep), [])
        self.assertTrue(all(r['status'] in ('applied', 'already') for r in rep['items']))
        self.assertTrue(all(r[0] == 'OK' for r in P.verify(self.payload, store.state)))
        corla = placed(store.state, CORLA)
        self.assertEqual((corla['bar1_value'], corla['bar1_max']), (19, 27))    # her wounds stay; her max HP is the payload's
        again = P.make_plan(self.payload, store.state)
        self.assertTrue(all(it['status'] == 'same' for it in again['items']))
        self.assertFalse(any(t['defaulttoken'] is True or t['avatar'] is True for t in again['tokens']))
        self.assertTrue(all(p['status'] == 'same' for p in again['placed']))

    def test_dry_run_lists_placed_tokens(self):
        moves = [p for p in self.plan['placed'] if p['status'] == 'change']
        self.assertEqual([(p['character'], p['old']['bar1_max'], p['new']['bar1_max'], p['hp']) for p in moves], [(CORLA, 24, 27, 19)])
        self.assertTrue(all('bar1_value' not in p['new'] for p in self.plan['placed']))
        text = P.describe(self.plan, self.payload, self.state)
        self.assertIn('PLACED   %s on "1 · The Mill Yard" (token %s): bar1_max 24 -> 27; current HP 19 left alone' % (CORLA, moves[0]['id']), text)

    def test_wounds_after_the_dry_run_are_kept(self):
        hurt = copy.deepcopy(self.state)
        placed(hurt, CORLA)['bar1_value'] = 12      # she takes another hit between the dry run and the apply
        store = P.FakeStore(hurt)
        rep = P.simulate(self.plan, store)
        self.assertEqual([r['status'] for r in rep['placed']], ['applied'])
        self.assertEqual((placed(store.state, CORLA)['bar1_value'], placed(store.state, CORLA)['bar1_max']), (12, 27))

    def test_dry_run_changes_nothing(self):
        store = P.FakeStore(self.state)
        rep = P.simulate(self.plan, store, dry=True)
        self.assertEqual(store.state, self.state)
        self.assertEqual(sum(r['status'] == 'would apply' for r in rep['items']), 3)

    def test_mod_scripts_carry_the_module(self):
        mods = self.m.mod_scripts()
        self.assertIn("'-build'", mods['mill_build.js'])
        self.assertIn('Lantern Wisp', mods['mill_encounters.js'])

    def test_missing_item_never_created(self):
        st = copy.deepcopy(self.state)
        del st['handouts']["The Miller's Notice"]
        pl = P.make_plan(self.payload, st)
        rep = P.simulate(pl, P.FakeStore(st))
        self.assertIn(('MISSING', "The Miller's Notice"), [(r['status'], r['name']) for r in rep['items']])


class TestPlants(unittest.TestCase):
    def setUp(self):
        self.tmp, self.folder, self.m, self.payload, self.state, self.plan = sample_copy()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_plant_stale_section(self):
        """Plant 1: someone edits a section in the campaign after the dry run. The apply refuses to touch it."""
        drifted = copy.deepcopy(self.state)
        drifted['handouts']['GM: The Wisps']['notes'] += '\n<p>A note the GM typed in Roll20.</p>'
        store = P.FakeStore(drifted)
        rep = P.simulate(self.plan, store)
        got = {r['name']: r for r in rep['items']}
        self.assertEqual(got['GM: The Wisps']['status'], 'STALE')
        self.assertEqual(store.state['handouts']['GM: The Wisps'], drifted['handouts']['GM: The Wisps'])   # untouched
        self.assertEqual(got['GM: The Lantern Mill (script)']['status'], 'applied')                        # the rest goes on
        self.assertIn(('MISMATCH', 'handout "GM: The Wisps"'), [r[:2] for r in P.verify(self.payload, store.state)])

    def test_plant_stale_payload(self):
        """Plant 1, the other form: a source section changes after the build. The check names the stale handout."""
        path = os.path.join(self.folder, 'adventure.md')
        text = open(path, encoding='utf-8').read().replace('gutters out', 'sputters out')
        open(path, 'w', encoding='utf-8').write(text)
        rows = check.check(self.folder)
        self.assertEqual(check.exit_code(rows), 1)
        stale = [r for r in rows if r[0] == 'STALE' and r[1] == 'payload.json']
        self.assertTrue(stale and "'GM: The Wisps'" in stale[0][2], rows)

    def test_plant_replacement_appears_twice(self):
        """Plant 2: a plan whose replacement's old text appears twice in the stored text. Refused, nothing written."""
        name = 'GM: The Lantern Mill (script)'
        live = self.state['handouts'][name]['notes']
        twice = next(live[i:i + 14] for i in range(len(live) - 14) if P.occurrences(live, live[i:i + 14]) == 2)
        bad = copy.deepcopy(self.plan)
        it = next(x for x in bad['items'] if x['name'] == name)
        it['edits'] = [{'old': twice, 'new': twice.upper()}] + it['edits']
        store = P.FakeStore(self.state)
        rep = P.simulate(bad, store)
        r = next(x for x in rep['items'] if x['name'] == name)
        self.assertEqual(r['status'], 'REFUSED')
        self.assertIn('appears 2 times', r['why'])
        self.assertEqual(store.state['handouts'][name]['notes'], live)

    def test_plant_hash_mismatch_after_apply(self):
        """Plant 3: the campaign stores something other than what was sent. The read-back hash catches it, and so does verify."""
        store = P.FakeStore(self.state, mangle=lambda t: t.replace('<strong>', '<b>').replace('</strong>', '</b>'))
        rep = P.simulate(self.plan, store)
        got = {r['name']: r['status'] for r in rep['items']}
        self.assertEqual(got['Corla Fennick (Ranger 3, Hunter)'], 'MISMATCH')
        self.assertEqual(got['GM: The Lantern Mill (script)'], 'MISMATCH')
        rows = P.verify(self.payload, store.state)
        self.assertIn('MISMATCH', [r[0] for r in rows])

    def test_plant_stale_placed_token(self):
        """Plant 4: a placed token's AC is changed in the campaign after the dry run. The apply leaves it alone, and verify flags it."""
        drifted = copy.deepcopy(self.state)
        placed(drifted, CORLA)['bar2_value'] = 17
        store = P.FakeStore(drifted)
        rep = P.simulate(self.plan, store)
        self.assertEqual([r['status'] for r in rep['placed']], ['STALE'])
        self.assertEqual(store.state['placed'], drifted['placed'])                       # untouched
        self.assertIn(rep['placed'][0], P.bad(rep))
        self.assertIn('MISMATCH', [r[0] for r in P.verify(self.payload, store.state) if r[1].startswith('placed')])

    def test_plant_encoded_text(self):
        """Plant 7: a Mod script stored the texts, so they come back URL-encoded. They snapshot, plan and verify as unchanged."""
        done = P.FakeStore(self.state)
        P.simulate(self.plan, done)                                   # a campaign holding exactly the payload
        plain = P.simulate(self.plan, P.FakeStore(self.state))
        for how in ('escape', 'uri'):
            store = P.FakeStore(done.state, encoded=how)
            self.assertTrue(store.state['handouts']["The Miller's Notice"]['notes'].startswith('%3C'), how)
            snap = store.snapshot()
            self.assertEqual(held(snap), held(done.state), how)
            self.assertTrue(all(it['status'] == 'same' for it in P.make_plan(self.payload, snap)['items']), how)
            self.assertTrue(all(r[0] == 'OK' for r in P.verify(self.payload, snap)), how)
            older = P.FakeStore(self.state, encoded=how)               # and the older draft applies as it does stored plain
            self.assertEqual([r['status'] for r in P.simulate(self.plan, older)['items']], [r['status'] for r in plain['items']], how)
            self.assertTrue(all(r[0] == 'OK' for r in P.verify(self.payload, older.snapshot())), how)
        for text in ('<p>50% off</p>', 'Odo %3Cmeans well', '<p>%3C is an encoded &lt;</p>'):
            self.assertEqual(P.decode_stored(text), text)              # plain text with a '%' is never decoded

    def test_plant_art_not_uploaded(self):
        """Plant 8: the art isn't uploaded. The dry run says so and the apply leaves avatars and token images as they are."""
        bare = without_art(self.state)
        plan = P.make_plan(self.payload, bare)
        self.assertTrue(all(t['avatar'] == 'art not uploaded' and t['image'] is None and 'imgsrc' not in t['bars'] for t in plan['tokens']))
        self.assertTrue(all('imgsrc' not in p['new'] for p in plan['placed']))
        self.assertIn('ART      %s: art not uploaded: avatar and token images left as is' % CORLA, P.describe(plan, self.payload, bare))
        store = P.FakeStore(bare)
        P.simulate(plan, store)
        self.assertEqual({n: c['avatar'] for n, c in store.state['characters'].items()}, {n: '' for n in bare['characters']})
        self.assertEqual({t['imgsrc'] for t in store.state['placed']}, {''})
        self.assertFalse([r for r in P.verify(self.payload, store.state) if r[0] != 'OK'])
        # uploaded art is still planned and applied
        payload = copy.deepcopy(self.payload)
        next(c for c in payload['characters'] if c['name'] == CORLA)['image'] = UPLOADED
        plan = P.make_plan(payload, bare)
        t = next(t for t in plan['tokens'] if t['character'] == CORLA)
        self.assertEqual((t['avatar'], t['bars']['imgsrc']), (True, UPLOADED))
        self.assertEqual(next(p for p in plan['placed'] if p['character'] == CORLA)['new']['imgsrc'], UPLOADED)
        store = P.FakeStore(bare)
        P.simulate(plan, store)
        self.assertEqual((store.state['characters'][CORLA]['avatar'], placed(store.state, CORLA)['imgsrc']), (UPLOADED, UPLOADED))

    def test_plant_unreadable_campaign(self):
        """Plant 5: the campaign's texts can't be read. The apply stops with an error and writes nothing."""
        store = P.FakeStore(self.state, unreadable=True)
        with self.assertRaises(P.ReadError):
            P.simulate(self.plan, store)
        self.assertEqual(store.state, self.state)


@unittest.skipUnless(NODE, 'Node is not installed: js/apply.js runs only in the browser here')
class TestApplyJs(unittest.TestCase):
    def setUp(self):
        self.tmp, self.folder, self.m, self.payload, self.state, self.plan = sample_copy()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_js(self, cmd, obj, state, *flags):
        fp, sp = os.path.join(self.tmp, 'file.json'), os.path.join(self.tmp, 'state.json')
        P.save(fp, obj)
        P.save(sp, state)
        r = subprocess.run([NODE, os.path.join(HERE, 'apply_js_harness.js'), cmd, fp, sp] + list(flags),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_snapshot_agrees_with_the_campaign(self):
        st = copy.deepcopy(self.state)
        st['handouts']["The Miller's Notice"]['notes'] = ''         # really empty: reads as empty, not as an error
        st['handouts']['GM: The Wisps']['notes'] = 'Odo %3Cmeans well, 50% of the time'   # plain, with '%': never decoded
        out = self.run_js('snapshot', self.payload, st)
        self.assertIsNone(out['error'])
        snap = out['snapshot']
        self.assertEqual(held(snap), held(st))

    def test_agrees_with_python(self):
        out = self.run_js('apply', self.plan, self.state)
        self.assertIsNone(out['error'])
        store = P.FakeStore(self.state)
        py = P.simulate(self.plan, store)
        self.assertEqual([r['status'] for r in out['report']['items']], [r['status'] for r in py['items']])
        self.assertEqual([r['status'] for r in out['report']['placed']], [r['status'] for r in py['placed']])
        for kind in ('handouts', 'characters'):
            for name, v in store.state[kind].items():
                self.assertEqual(out['state'][kind][name], v, name)
        self.assertEqual(out['state']['placed'], store.state['placed'])
        self.assertTrue(all(r[0] == 'OK' for r in P.verify(self.payload, out['state'])))
        corla = placed(out['state'], CORLA)
        self.assertEqual((corla['bar1_value'], corla['bar1_max']), (19, 27))   # current HP left alone, max HP the payload's

    def test_dry_changes_nothing(self):
        out = self.run_js('apply', self.plan, self.state, '--dry')
        self.assertEqual(sum(x['status'] == 'would apply' for x in out['report']['items']), 3)
        self.assertEqual([x['status'] for x in out['report']['placed']], ['would apply'])
        self.assertEqual(held(out['state']), held(self.state))

    def test_plants(self):
        drifted = copy.deepcopy(self.state)
        drifted['handouts']['GM: The Wisps']['notes'] += '\n<p>A note the GM typed in Roll20.</p>'
        st = {r['name']: r['status'] for r in self.run_js('apply', self.plan, drifted)['report']['items']}
        self.assertEqual(st['GM: The Wisps'], 'STALE')

        name = 'GM: The Lantern Mill (script)'
        live = self.state['handouts'][name]['notes']
        twice = next(live[i:i + 14] for i in range(len(live) - 14) if P.occurrences(live, live[i:i + 14]) == 2)
        bad = copy.deepcopy(self.plan)
        it = next(x for x in bad['items'] if x['name'] == name)
        it['edits'] = [{'old': twice, 'new': twice.upper()}] + it['edits']
        out = self.run_js('apply', bad, self.state)
        r = next(x for x in out['report']['items'] if x['name'] == name)
        self.assertEqual(r['status'], 'REFUSED')
        self.assertIn('appears 2 times', r['why'])
        self.assertEqual(out['state']['handouts'][name]['notes'], live)

        st = {r['name']: r['status'] for r in self.run_js('apply', self.plan, self.state, '--mangle')['report']['items']}
        self.assertEqual(st[CORLA], 'MISMATCH')

        moved = copy.deepcopy(self.state)
        placed(moved, CORLA)['bar2_value'] = 17
        out = self.run_js('apply', self.plan, moved)
        self.assertEqual([x['status'] for x in out['report']['placed']], ['STALE'])
        self.assertEqual(out['state']['placed'], moved['placed'])

    def test_plant_unreadable_campaign(self):
        """A read that fails (the editor's reader throws, or there is none) stops the snapshot and the apply, nothing written."""
        for how in ('--unreadable', '--no-reader'):
            for cmd, obj in (('snapshot', self.payload), ('apply', self.plan)):
                out = self.run_js(cmd, obj, self.state, how)
                self.assertIn("can't read the notes of", out['error'] or '', (how, cmd))
                self.assertEqual(held(out['state']), held(self.state), (how, cmd))
        # a read that fails after the texts are read and checked (the default tokens come later) still writes nothing
        out = self.run_js('apply', self.plan, self.state, '--unreadable', 'defaulttoken')
        self.assertIn("can't read the defaulttoken of", out['error'] or '')
        self.assertEqual(held(out['state']), held(self.state))

    def test_plant_encoded_text(self):
        """Text a Mod script stored URL-encoded reads decoded: the snapshot is the plain text, and the apply goes as it does plain."""
        plain = self.run_js('apply', self.plan, self.state)
        for how in ('escape', 'uri'):
            out = self.run_js('snapshot', self.payload, self.state, '--encoded', how)
            self.assertIsNone(out['error'], how)
            self.assertEqual(held(out['snapshot']), held(self.state), how)
            out = self.run_js('apply', self.plan, self.state, '--encoded', how)
            self.assertEqual([r['status'] for r in out['report']['items']], [r['status'] for r in plain['report']['items']], how)
            changed = {r['name'] for r in out['report']['items'] if r['status'] == 'applied'}
            for kind, field in (('handouts', 'notes'), ('characters', 'bio')):
                for name, v in out['state'][kind].items():
                    want = plain['state'][kind][name][field]
                    self.assertEqual(v[field] if name in changed else P.decode_stored(v[field]), want, (how, name))

    def test_art_not_uploaded(self):
        bare = without_art(self.state)
        out = self.run_js('apply', P.make_plan(self.payload, bare), bare)
        self.assertIsNone(out['error'])
        self.assertEqual({n: c['avatar'] for n, c in out['state']['characters'].items()}, {n: '' for n in bare['characters']})
        self.assertEqual({t['imgsrc'] for t in out['state']['placed']}, {''})
        self.assertEqual(placed(out['state'], CORLA)['bar1_max'], 27)          # the bars still change

    def test_plant_unknown_campaign(self):
        """A file for one campaign refuses to run where the page's campaign number can't be read, or is another."""
        plan = dict(self.plan, campaign='4242')
        for flags, want in (((), "can't be read: refusing to run"), (('--campaign', '9999'), 'this is campaign 9999')):
            out = self.run_js('apply', plan, self.state, *flags)
            self.assertIn(want, out['error'] or '', flags)
            self.assertEqual(held(out['state']), held(self.state), flags)
        out = self.run_js('snapshot', dict(self.payload, campaign='4242'), self.state)
        self.assertIn("can't be read: refusing to run", out['error'] or '')
        out = self.run_js('apply', plan, self.state, '--campaign', '4242')
        self.assertIsNone(out['error'])
        self.assertEqual(sum(x['status'] == 'applied' for x in out['report']['items']), 3)

if __name__ == '__main__':
    unittest.main()
