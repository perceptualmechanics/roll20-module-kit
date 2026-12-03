"""Fingerprints, the dry run, the simulated apply and the verify step.

The flow (every step but the apply runs offline):

  state.json   what the campaign holds now, for this module's handouts and characters only. In a real game the apply
               script's snapshot() writes it from the GM's own signed-in editor tab; for the sample it is a fake file.
  plan.json    the dry run: payload.json against state.json. Per item: the old hash (what is stored), the new hash (what the
               payload says), a readable diff, and the minimal replacements that turn the old text into the new. Each
               replacement's `old` appears exactly once in the text at the moment it is applied.
  apply        js/apply.js in the GM's tab (or simulate() here, its mirror, against a fake state file): checks each item's
               live hash is the plan's old hash (else STALE: the campaign changed since the dry run), applies the
               replacements (each `old` must appear exactly once, else REFUSED), checks the result has the new hash, writes
               it, reads it back and hashes it again (MISMATCH if what landed is not what was sent).
  verify       a fresh state.json against the payload: every item's stored hash is the payload's.

Text is compared and hashed exactly as stored (SHA-256 of the UTF-8 text).
"""
import copy
import difflib
import json

from .module import sha256_text

EMPTY = sha256_text('')
MERGE = 24      # replacements closer than this many characters are merged into one
STEP = 12       # context grows this many characters a side until the `old` is unique
MIN_OLD = 16    # and is at least this long, so a person reading the plan can see where it lands


def occurrences(text, s):
    """How many times s appears in text, overlaps counted (so 'aa' appears twice in 'aaa': ambiguous, refused)."""
    if s == '':
        return 1 if text == '' else 2      # '' is only a valid `old` for an empty text (a first write)
    n, i = 0, text.find(s)
    while i >= 0:
        n += 1
        i = text.find(s, i + 1)
    return n


def replace_once(text, old, new):
    if old == '':
        return new
    i = text.find(old)
    return text[:i] + new + text[i + len(old):]


def plan_edits(old, new):
    """Minimal replacements, in application order, turning old into new. Each `old` is unique when it is applied."""
    if old == new:
        return []
    if old == '':
        return [{'old': '', 'new': new}]
    chunks = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        if chunks and i1 - chunks[-1][1] < MERGE:
            chunks[-1] = [chunks[-1][0], i2, chunks[-1][2], j2]
        else:
            chunks.append([i1, i2, j1, j2])
    cur, edits = old, []
    for i1, i2, j1, j2 in reversed(chunks):         # right to left: text left of a chunk never moves
        a, b = i1, i2
        while (b - a < MIN_OLD or occurrences(cur, cur[a:b]) != 1) and not (a == 0 and b == len(cur)):
            a, b = max(0, a - STEP), min(len(cur), b + STEP)
        repl = cur[a:i1] + new[j1:j2] + cur[i2:b]
        edits.append({'old': cur[a:b], 'new': repl})
        cur = cur[:a] + repl + cur[b:]
    if cur != new:
        raise AssertionError('plan_edits did not reach the new text')
    return edits


def apply_edits(text, edits):
    """(result, None) or (None, reason). The same rule as js/apply.js."""
    for k, e in enumerate(edits):
        n = occurrences(text, e['old'])
        if n != 1:
            shown = e['old'] if len(e['old']) <= 60 else e['old'][:57] + '...'
            return None, 'replacement %d: its old text appears %d times (must be exactly once): %r' % (k + 1, n, shown)
        text = replace_once(text, e['old'], e['new'])
    return text, None


# ---------- the stored state ----------

def empty_state(payload):
    return {'kit_state': 1, 'campaign': payload.get('campaign'), 'handouts': {}, 'characters': {}}


def items(payload):
    """(kind, name, field, new text) for every text the payload sends."""
    for h in payload['handouts']:
        yield 'handout', h['name'], 'notes', h['notes']
    for c in payload['characters']:
        yield 'character', c['name'], 'bio', c['bio']


def stored(state, kind, name, field):
    coll = state.get('handouts' if kind == 'handout' else 'characters', {})
    if name not in coll:
        return None
    return coll[name].get(field) or ''


def bars(c):
    """What the default token and the character's tokens should carry (lifted from the source apply.js)."""
    return {'bar1_value': c['hp'], 'bar1_max': c['hp'], 'bar2_value': c['ac'], 'imgsrc': c['image']}


def img_id(u):
    """An avatar is the same picture at any size (max/med/thumb): only a different image is a change (lifted)."""
    import re
    u = re.sub(r'/(max|med|thumb|original)\.(webp|png|jpg|jpeg|gif)', r'/*.\2', str(u or ''))
    return re.sub(r'\?.*$', '', u)


def differs(obj, want):
    return any(str('' if obj.get(k) is None else obj.get(k)) != str(want[k]) for k in want)


# ---------- the dry run ----------

def make_plan(payload, state):
    plan = {'kit_plan': 1, 'module': payload['module'], 'campaign': payload.get('campaign'),
            'payload_made': payload.get('made'), 'state_taken': state.get('taken'), 'items': [], 'tokens': []}
    for kind, name, field, new in items(payload):
        old = stored(state, kind, name, field)
        it = {'kind': kind, 'name': name, 'field': field, 'new_hash': sha256_text(new)}
        if old is None:
            it.update(status='missing', old_hash=None, edits=[])
        else:
            it.update(old_hash=sha256_text(old), edits=plan_edits(old, new))
            it['status'] = 'change' if it['edits'] else 'same'
        plan['items'].append(it)
    for c in payload['characters']:
        ch = state.get('characters', {}).get(c['name'])
        t = {'character': c['name'], 'image': c['image'], 'bars': bars(c), 'avatar': None, 'defaulttoken': None}
        if ch is not None:
            t['avatar'] = img_id(ch.get('avatar')) != img_id(c['image'])
            dt = ch.get('defaulttoken')
            t['defaulttoken'] = 'none set' if not dt else differs(dt, bars(c))
        plan['tokens'].append(t)
    return plan


def describe(plan, payload, state, diff_lines=24):
    """The readable dry run: one block per item, old hash -> new hash and a diff."""
    new_text = {(k, n): t for k, n, _, t in items(payload)}
    out = []
    counts = {}
    for it in plan['items']:
        counts[it['status']] = counts.get(it['status'], 0) + 1
        label = '%s "%s" (%s)' % (it['kind'], it['name'], it['field'])
        if it['status'] == 'missing':
            out.append('MISSING  %s: not in the campaign. Run the builder Mod script first; the apply never creates.' % label)
            continue
        if it['status'] == 'same':
            out.append('same     %s  %s' % (label, it['new_hash'][:12]))
            continue
        out.append('CHANGE   %s  %s -> %s  (%d replacement%s)' % (label, it['old_hash'][:12], it['new_hash'][:12],
                                                                    len(it['edits']), '' if len(it['edits']) == 1 else 's'))
        old = stored(state, it['kind'], it['name'], it['field'])
        d = list(difflib.unified_diff(old.splitlines(), new_text[(it['kind'], it['name'])].splitlines(), 'stored', 'payload',
                                      lineterm='', n=0))[2:]
        for ln in d[:diff_lines]:
            out.append('           ' + (ln if len(ln) <= 150 else ln[:147] + '...'))
        if len(d) > diff_lines:
            out.append('           ... %d more diff lines' % (len(d) - diff_lines))
    for t in plan['tokens']:
        what = [k for k in ('avatar', 'defaulttoken') if t[k] is True] + (['default token: none set'] if t['defaulttoken'] == 'none set' else [])
        if what:
            out.append('TOKEN    %s: %s (HP %s, AC %s)' % (t['character'], ', '.join(what), t['bars']['bar1_value'], t['bars']['bar2_value']))
    out.append('dry run: %s. Placed tokens on every page are checked in the tab when the apply runs.'
               % ', '.join('%d %s' % (v, k) for k, v in sorted(counts.items())))
    return '\n'.join(out)


# ---------- the simulated apply (a mirror of js/apply.js) ----------

class FakeStore:
    """A stored-state file standing in for the campaign. mangle(text) models a store that changes what it is given."""
    def __init__(self, state, mangle=None):
        self.state = copy.deepcopy(state)
        self.mangle = mangle

    def read(self, kind, name, field):
        return stored(self.state, kind, name, field)

    def write(self, kind, name, field, text):
        coll = self.state['handouts' if kind == 'handout' else 'characters']
        coll[name][field] = self.mangle(text) if self.mangle else text


def simulate(plan, store, dry=False):
    report = {'dry': dry, 'items': [], 'tokens': []}
    for it in plan['items']:
        r = {'kind': it['kind'], 'name': it['name'], 'field': it['field']}
        live = store.read(it['kind'], it['name'], it['field'])
        if live is None:
            r['status'] = 'MISSING'
        else:
            h = sha256_text(live)
            if h == it['new_hash']:
                r['status'] = 'already'
            elif h != it['old_hash']:
                r.update(status='STALE', why='stored text is %s, the plan expects %s: it changed since the dry run; snapshot and plan again'
                         % (h[:12], (it['old_hash'] or '')[:12]))
            else:
                text, why = apply_edits(live, it['edits'])
                if why:
                    r.update(status='REFUSED', why=why)
                elif sha256_text(text) != it['new_hash']:
                    r.update(status='REFUSED', why='the replacements give %s, not the plan\'s new hash %s' % (sha256_text(text)[:12], it['new_hash'][:12]))
                elif dry:
                    r['status'] = 'would apply'
                else:
                    store.write(it['kind'], it['name'], it['field'], text)
                    back = sha256_text(store.read(it['kind'], it['name'], it['field']))
                    r['readback'] = back
                    r['status'] = 'applied' if back == it['new_hash'] else 'MISMATCH'
                    if r['status'] == 'MISMATCH':
                        r['why'] = 'read back %s after writing %s: the store changed what it was given' % (back[:12], it['new_hash'][:12])
        report['items'].append(r)
    for t in plan['tokens']:
        ch = store.state.get('characters', {}).get(t['character'])
        if ch is None:
            continue
        r = {'character': t['character'], 'avatar': False, 'defaulttoken': False}
        if img_id(ch.get('avatar')) != img_id(t['image']):
            r['avatar'] = True
            if not dry:
                ch['avatar'] = t['image']
        dt = ch.get('defaulttoken')
        if dt and differs(dt, t['bars']):
            r['defaulttoken'] = True
            if not dry:
                dt.update(t['bars'])
        report['tokens'].append(r)
    return report


def report_text(report):
    out = []
    for r in report['items']:
        out.append('  %-11s %s "%s"%s' % (r['status'], r['kind'], r['name'], ('  ' + r['why']) if r.get('why') else ''))
    for t in report['tokens']:
        if t['avatar'] or t['defaulttoken']:
            out.append('  %-11s %s: %s' % ('token', t['character'], ', '.join(k for k in ('avatar', 'defaulttoken') if t[k])))
    return '\n'.join(out)


def bad(report):
    return [r for r in report['items'] if r['status'] in ('STALE', 'REFUSED', 'MISMATCH', 'MISSING')]


# ---------- verify ----------

def verify(payload, state):
    """[(status, label, detail)]: OK when the stored text's hash is the payload's."""
    rows = []
    for kind, name, field, new in items(payload):
        s = stored(state, kind, name, field)
        label = '%s "%s"' % (kind, name)
        if s is None:
            rows.append(('MISSING', label, 'not in the campaign'))
        elif sha256_text(s) == sha256_text(new):
            rows.append(('OK', label, sha256_text(new)[:12]))
        else:
            rows.append(('MISMATCH', label, 'stored %s, payload %s' % (sha256_text(s)[:12], sha256_text(new)[:12])))
    for c in payload['characters']:
        ch = state.get('characters', {}).get(c['name'])
        if ch is None:
            continue
        dt = ch.get('defaulttoken')
        if dt and differs(dt, bars(c)):
            rows.append(('MISMATCH', 'token "%s"' % c['name'], 'default token bars or image differ from the payload'))
    return rows


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write('\n')
