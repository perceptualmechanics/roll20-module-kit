"""Every test, run with: python3 kit.py test

  TestMarkdown        the standard-library Markdown converter on what handouts use
  TestEdits           the minimal replacements always reach the new text, each `old` unique when applied
  TestSampleEndToEnd  the sample module: generate, check, dry run, simulated apply, verify, and a second dry run that
                      finds nothing left to do
  TestPlants          the three planted faults, each caught: a stale section, a replacement that appears twice, and a
                      hash mismatch after apply (plus the stale-payload form of a stale section)
  TestApplyJs         js/apply.js itself, in Node against a fake campaign, agrees with the Python mirror on the sample
                      and catches the same plants (skipped when Node is not installed)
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
        again = P.make_plan(self.payload, store.state)
        self.assertTrue(all(it['status'] == 'same' for it in again['items']))
        self.assertFalse(any(t['defaulttoken'] is True or t['avatar'] is True for t in again['tokens']))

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


@unittest.skipUnless(NODE, 'Node is not installed: js/apply.js runs only in the browser here')
class TestApplyJs(unittest.TestCase):
    def setUp(self):
        self.tmp, self.folder, self.m, self.payload, self.state, self.plan = sample_copy()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_js(self, plan, state, mode=''):
        pp, sp = os.path.join(self.tmp, 'plan.json'), os.path.join(self.tmp, 'state.json')
        P.save(pp, plan)
        P.save(sp, state)
        r = subprocess.run([NODE, os.path.join(HERE, 'apply_js_harness.js'), pp, sp] + ([mode] if mode else []),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_agrees_with_python(self):
        out = self.run_js(self.plan, self.state)
        store = P.FakeStore(self.state)
        py = P.simulate(self.plan, store)
        self.assertEqual([r['status'] for r in out['report']['items']], [r['status'] for r in py['items']])
        for kind in ('handouts', 'characters'):
            for name, v in store.state[kind].items():
                self.assertEqual(out['state'][kind][name], v, name)
        self.assertTrue(all(r[0] == 'OK' for r in P.verify(self.payload, out['state'])))
        corla = next(t for t in out['placed'] if t['name'].startswith('Corla'))
        self.assertEqual(corla['bar1_value'], 27)       # the placed token was updated too

    def test_dry_changes_nothing(self):
        out = self.run_js(self.plan, self.state, 'dry')
        self.assertEqual(sum(x['status'] == 'would apply' for x in out['report']['items']), 3)
        self.assertEqual(out['state']['handouts'], self.state['handouts'])
        self.assertEqual({k: v['bio'] for k, v in out['state']['characters'].items()},
                         {k: v['bio'] for k, v in self.state['characters'].items()})

    def test_plants(self):
        drifted = copy.deepcopy(self.state)
        drifted['handouts']['GM: The Wisps']['notes'] += '\n<p>A note the GM typed in Roll20.</p>'
        st = {r['name']: r['status'] for r in self.run_js(self.plan, drifted)['report']['items']}
        self.assertEqual(st['GM: The Wisps'], 'STALE')

        name = 'GM: The Lantern Mill (script)'
        live = self.state['handouts'][name]['notes']
        twice = next(live[i:i + 14] for i in range(len(live) - 14) if P.occurrences(live, live[i:i + 14]) == 2)
        bad = copy.deepcopy(self.plan)
        it = next(x for x in bad['items'] if x['name'] == name)
        it['edits'] = [{'old': twice, 'new': twice.upper()}] + it['edits']
        out = self.run_js(bad, self.state)
        r = next(x for x in out['report']['items'] if x['name'] == name)
        self.assertEqual(r['status'], 'REFUSED')
        self.assertIn('appears 2 times', r['why'])
        self.assertEqual(out['state']['handouts'][name]['notes'], live)

        st = {r['name']: r['status'] for r in self.run_js(self.plan, self.state, 'mangle')['report']['items']}
        self.assertEqual(st['Corla Fennick (Ranger 3, Hunter)'], 'MISMATCH')


if __name__ == '__main__':
    unittest.main()
