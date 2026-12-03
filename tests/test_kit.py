"""Every test, run with: python3 kit.py test

  TestMarkdown        the standard-library Markdown converter on what handouts use, links and code spans among them
  TestEdits           the minimal replacements always reach the new text, each `old` unique when applied
  TestCli             an option given without its value is an error, not a crash
  TestSampleEndToEnd  the sample module: generate, check, dry run, simulated apply, verify, and a second dry run that
                      finds nothing left to do
  TestPlants          the planted faults, each caught: a stale section, a replacement that appears twice, a hash
                      mismatch after apply (plus the stale-payload form of a stale section), a stale placed token, a
                      campaign that can't be read, text a Mod script stored URL-encoded, art that isn't uploaded, a
                      default token or avatar changed after the dry run, and token images that differ only by Roll20's query
  TestApplyJs         js/apply.js itself, in Node against a fake campaign: its snapshot and apply agree with the Python
                      mirror on the sample, it catches the same plants, it refuses a campaign it can't identify, and a
                      read that never answers stops it (skipped when Node is not installed)
  TestBuilderJs       the builder Mod script itself, in Node against a fake Mod sandbox: the bios and notes it writes are
                      the payload's, and with art uploaded, on a first build or a rerun, it places every token and sets
                      the PCs' default tokens and every avatar, once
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
import unittest.mock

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


def with_art(payload, state, query=lambda i: ''):
    """The payload with every image uploaded, and the campaign holding it as Roll20 does: each token's image with a
    cache-busting query of Roll20's own (query(i) for the i-th token)."""
    payload, st = copy.deepcopy(payload), copy.deepcopy(state)
    for c in payload['characters']:
        c['image'] = 'https://files.d20.io/images/%d/%s/thumb.webp' % (len(c['name']), c['key'])
    img = {c['name']: c['image'] for c in payload['characters']}
    for i, (name, ch) in enumerate(st['characters'].items()):
        ch['avatar'] = img[name] + query(100 + i)
        if ch.get('defaulttoken'):
            ch['defaulttoken']['imgsrc'] = img[name] + query(200 + i)
    for i, t in enumerate(st['placed']):
        t['imgsrc'] = img[t['character']] + query(i)
    return payload, st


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

    def test_links_are_escaped(self):
        """A link's URL is an attribute value: quotes are escaped, and only web, mail and relative links are made."""
        self.assertIn('<a href="a&quot;onmouseover=&quot;x">x</a>', mdhtml.markdown('[x](a"onmouseover="x)'))
        self.assertIn('<a href="https://example.com/?a=1&amp;b=2">site</a>', mdhtml.markdown('[site](https://example.com/?a=1&b=2)'))
        self.assertIn('<a href="#top">up</a>', mdhtml.markdown('[up](#top)'))
        self.assertIn('<a href="mailto:gm@example.com"><strong>mail</strong></a>', mdhtml.markdown('[**mail**](mailto:gm@example.com)'))
        for bad in ('[x](javascript:alert)', '[x](JavaScript:alert)', '[x](data:text/html,hi)', '[x](vbscript:y)'):
            h = mdhtml.markdown(bad)
            self.assertNotIn('<a ', h, bad)
            self.assertEqual(h, '<p>%s</p>' % bad, bad)

    def test_code_spans_are_literal(self):
        h = mdhtml.markdown('`**not bold** [x](y) <b>` and **bold**')
        self.assertEqual(h, '<p><code>**not bold** [x](y) &lt;b&gt;</code> and <strong>bold</strong></p>')
        self.assertEqual(mdhtml.markdown('a\x00b'), '<p>a\ufffdb</p>')       # NUL is never markup (CommonMark: U+FFFD)

    def test_list_type_change_starts_a_new_list(self):
        self.assertEqual(mdhtml.markdown('1. one\n2. two\n- three'),
                         '<ol>\n<li>one</li>\n<li>two</li>\n</ol>\n<ul>\n<li>three</li>\n</ul>')
        self.assertEqual(mdhtml.markdown('- a\n  1. x\n  - y'),
                         '<ul>\n<li>a\n<ol>\n<li>x</li>\n</ol>\n<ul>\n<li>y</li>\n</ul>\n</li>\n</ul>')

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


class TestCli(unittest.TestCase):
    def test_option_without_its_value(self):
        import io
        import kit
        err = io.StringIO()
        with unittest.mock.patch('sys.stderr', err):
            self.assertEqual(kit.main(['kit.py', 'plan', SAMPLE, '--state']), 2)
        self.assertIn('--state needs a value', err.getvalue())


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

    def test_tokens_in_the_report(self):
        """The apply reports what it did to each avatar and default token: Corla's default token goes from 24 to 27 HP."""
        rep = P.simulate(self.plan, P.FakeStore(self.state))
        tok = {r['character']: r for r in rep['tokens']}
        self.assertEqual(tok[CORLA]['defaulttoken'], 'applied')
        self.assertEqual({r['defaulttoken'] for n, r in tok.items() if n != CORLA}, {None})
        rep = P.simulate(self.plan, P.FakeStore(self.state), dry=True)
        self.assertEqual(next(r for r in rep['tokens'] if r['character'] == CORLA)['defaulttoken'], 'would apply')

    def test_plant_stale_token(self):
        """Plant 9: a default token or an avatar changed in the campaign after the dry run. The apply leaves it alone (STALE)."""
        drifted = copy.deepcopy(self.state)
        drifted['characters'][CORLA]['defaulttoken']['bar2_value'] = 17
        store = P.FakeStore(drifted)
        rep = P.simulate(self.plan, store)
        r = next(r for r in rep['tokens'] if r['character'] == CORLA)
        self.assertEqual(r['defaulttoken'], 'STALE')
        self.assertIn(r, P.bad(rep))
        self.assertEqual(store.state['characters'][CORLA]['defaulttoken'], drifted['characters'][CORLA]['defaulttoken'])
        # an avatar someone picked in Roll20 after the dry run
        payload = copy.deepcopy(self.payload)
        next(c for c in payload['characters'] if c['name'] == CORLA)['image'] = UPLOADED
        bare = without_art(self.state)
        plan = P.make_plan(payload, bare)
        picked = copy.deepcopy(bare)
        picked['characters'][CORLA]['avatar'] = 'https://files.d20.io/images/2/other/max.png?2'
        store = P.FakeStore(picked)
        rep = P.simulate(plan, store)
        self.assertEqual(next(r for r in rep['tokens'] if r['character'] == CORLA)['avatar'], 'STALE')
        self.assertEqual(store.state['characters'][CORLA]['avatar'], picked['characters'][CORLA]['avatar'])

    def test_plant_image_query(self):
        """Plant 10: Roll20 adds a query of its own to every token's image (thumb.webp?1234567). The same picture with
        another query is no change: the plan has none, the apply takes none for STALE, and verify passes."""
        payload, st = with_art(self.payload, self.state, query=lambda i: '?%d' % (1000 + i))
        plan = P.make_plan(payload, st)
        self.assertFalse([t for t in plan['tokens'] if t['avatar'] is True or (t['defaulttoken'] is True and t['character'] != CORLA)])
        self.assertEqual([(p['character'], sorted(k for k in p['new'] if P.differs({k: p['old'][k]}, {k: p['new'][k]})))
                          for p in plan['placed'] if p['status'] == 'change'], [(CORLA, ['bar1_max'])])
        _, later = with_art(self.payload, self.state, query=lambda i: '?%d' % (5000 + i))   # a fresh query since the dry run
        store = P.FakeStore(later)
        self.assertEqual(P.bad(P.simulate(plan, store)), [])
        self.assertTrue(all(r[0] == 'OK' for r in P.verify(payload, store.state)))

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

    def test_snapshot_download_is_not_a_link_on_the_page(self):
        """Roll20 opens a link clicked on its page in a new tab, so a download link put on the page never saves: live,
        state.json opened as a tab when clicked, and Chrome's pop-up blocker stopped it when the page clicked it. The
        snapshot clicks its link off the page."""
        out = self.run_js('snapshot', self.payload, self.state, '--page')
        self.assertIsNone(out['error'])
        self.assertEqual(out['opened'], [])
        self.assertEqual([x['download'] for x in out['saved']], ['state.json'])
        self.assertEqual(held(json.loads(out['saved'][0]['text'])), held(self.state))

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
                if how == '--no-reader':
                    self.assertIn('_getLatestBlob', out['error'], cmd)      # the reason names what the editor lacks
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

    def test_tokens_agree_with_python(self):
        for st in (self.state, self.stale_token()):
            out = self.run_js('apply', self.plan, st)
            self.assertIsNone(out['error'])
            store = P.FakeStore(st)
            self.assertEqual(out['report']['tokens'], P.simulate(self.plan, store)['tokens'])
            self.assertEqual(out['state']['characters'], store.state['characters'])
        out = self.run_js('apply', self.plan, self.stale_token())
        self.assertEqual(next(r for r in out['report']['tokens'] if r['character'] == CORLA)['defaulttoken'], 'STALE')
        self.assertEqual(out['state']['characters'][CORLA]['defaulttoken']['bar1_max'], 24)          # untouched

    def test_image_query(self):
        """A token image that differs only by Roll20's query is the same image to apply.js, as to the plan."""
        payload, st = with_art(self.payload, self.state, query=lambda i: '?%d' % (1000 + i))
        _, later = with_art(self.payload, self.state, query=lambda i: '?%d' % (5000 + i))
        out = self.run_js('apply', P.make_plan(payload, st), later)
        self.assertIsNone(out['error'])
        self.assertEqual([r['status'] for r in out['report']['placed']], ['applied'])
        self.assertFalse([r for r in out['report']['tokens'] if r['defaulttoken'] in P.BAD or r['avatar'] in P.BAD])

    def stale_token(self):
        st = copy.deepcopy(self.state)
        st['characters'][CORLA]['defaulttoken']['bar2_value'] = 17
        return st

    def test_read_that_never_answers(self):
        """A read whose callback never fires stops the run with an error after the read timeout, nothing written."""
        for cmd, obj in (('snapshot', self.payload), ('apply', self.plan)):
            out = self.run_js(cmd, obj, self.state, '--silent', 'bio')
            self.assertIn("can't read the bio of", out['error'] or '', cmd)
            self.assertIn('no answer', out['error'] or '', cmd)
            self.assertEqual(held(out['state']), held(self.state), cmd)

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

@unittest.skipUnless(NODE, 'Node is not installed: the builder Mod script runs only in Roll20 here')
class TestBuilderJs(unittest.TestCase):
    """The builder Mod script itself, in Node against a fake Mod sandbox."""
    def setUp(self):
        self.tmp, self.folder, self.m, self.payload, self.state, self.plan = sample_copy()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, *commands, script=None):
        r = subprocess.run([NODE, os.path.join(HERE, 'build_js_harness.js'), script or os.path.join(self.m.out, 'mill_build.js')] + list(commands),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def upload_art(self):
        """module.json with every image in the library, rebuilt; returns the payload."""
        path = os.path.join(self.folder, 'module.json')
        cfg = P.load(path)
        cfg['images'] = {k: '%d/%s/thumb.png?1' % (i + 1, k) for i, k in enumerate(cfg['images'])}
        P.save(path, cfg)
        return Module(self.folder).build()

    def test_rerun_after_the_art_is_uploaded(self):
        """Built without art, then rebuilt with it and reinstalled: the rerun adds the map, every token, the default tokens
        and the avatars, once, and says so; walls and notes aren't drawn twice. A third run adds nothing."""
        bare = os.path.join(self.tmp, 'bare_build.js')
        shutil.copy(os.path.join(self.m.out, 'mill_build.js'), bare)
        alone = self.build('!mill-build', script=bare)
        payload = self.upload_art()
        art = os.path.join(self.m.out, 'mill_build.js')
        fresh = self.build('!mill-build')
        out = self.build('!mill-build', '--', art, '!mill-build', script=bare)
        kinds = lambda o: sorted((x['type'], x['props'].get('layer', '')) for x in o['objects'])
        self.assertEqual(kinds(out), kinds(fresh))                     # the same pieces as a build with the art from the start
        self.assertEqual([x for x in kinds(out) if x[0] == 'path'], [x for x in kinds(alone) if x[0] == 'path'])
        chars = {o['props']['name']: o['props'] for o in out['objects'] if o['type'] == 'character'}
        self.assertEqual({n: c.get('avatar') for n, c in chars.items()}, {c['name']: c['image'] for c in payload['characters']})
        said = out['chat'][-1]
        for what in ('map', 'Lantern Wisp x3', 'Odo Brannock', 'Corla Fennick', 'avatars'):
            self.assertIn(what, said)
        again = self.build('!mill-build', '--', art, '!mill-build', '!mill-build', script=bare)
        self.assertEqual(kinds(again), kinds(out))
        self.assertIn('Built: nothing new', again['chat'][-1])

    def test_bios_agree_with_the_payload(self):
        """Every bio the builder writes, on build and on refresh, is the payload's: the plan and verify compare against it."""
        for cmds in (('!mill-build',), ('!mill-build', '!mill-refresh')):
            out = self.build(*cmds)
            bios = {o['props']['name']: o['props']['bio'] for o in out['objects'] if o['type'] == 'character'}
            self.assertEqual(bios, {c['name']: c['bio'] for c in self.payload['characters']}, cmds)
            notes = {o['props']['name']: o['props']['notes'] for o in out['objects'] if o['type'] == 'handout'}
            self.assertEqual(notes, {h['name']: h['notes'] for h in self.payload['handouts']}, cmds)

    def test_tokens_with_art_uploaded(self):
        """With the art uploaded: the map, the PCs' tokens and default tokens, the wisps on the GM layer and Odo."""
        payload = self.upload_art()
        out = self.build('!mill-build')
        self.assertNotIn('not uploaded', ' '.join(out['chat']))
        chars = {o['id']: o['props'] for o in out['objects'] if o['type'] == 'character'}
        graphics = [o['props'] for o in out['objects'] if o['type'] == 'graphic']
        by_char = {c['name']: c for c in payload['characters']}
        self.assertEqual([g['layer'] for g in graphics if g['layer'] == 'map'], ['map'])
        for c in chars.values():
            self.assertEqual(c['avatar'], by_char[c['name']]['image'], c['name'])
        tokens = [(chars[g['represents']]['name'], g['layer']) for g in graphics if g.get('represents')]
        pcs = [c['name'] for c in payload['characters'] if c['pc']]
        self.assertEqual(sorted(tokens), sorted([(n, 'objects') for n in pcs] + [('Lantern Wisp', 'gmlayer')] * 3 + [('Odo Brannock', 'objects')]))
        for g in graphics:
            if g.get('represents'):
                c = by_char[chars[g['represents']]['name']]
                self.assertEqual((g['imgsrc'], g['bar1_value'], g['bar1_max'], g['bar2_value']), (c['image'], c['hp'], c['hp'], c['ac']))
        for c in chars.values():
            dt = c.get('defaulttoken')
            self.assertEqual(dt is not None, c['name'] in pcs, c['name'])
            if dt:
                self.assertFalse(P.differs(dt, P.bars(by_char[c['name']])), c['name'])


if __name__ == '__main__':
    unittest.main()
