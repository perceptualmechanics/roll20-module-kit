#!/usr/bin/env python3
"""Roll20 module kit. Python 3, standard library only.

    python3 kit.py new MODULE_DIR [--title T] [--command c]   a starter module (module.json, an adventure, a PC)
    python3 kit.py build MODULE_DIR                           out/payload.json and the two Mod scripts
    python3 kit.py check MODULE_DIR                           are the outputs what a build makes now? (FRESH / STALE)
    python3 kit.py plan MODULE_DIR --state STATE.json         the dry run: old hash, new hash, a diff and the replacements
                                                              per item; writes out/plan.json
    python3 kit.py simulate MODULE_DIR --state STATE.json     the apply, offline, against a fake stored-state file;
                       [--plan PLAN] [--out AFTER.json] [--dry]  writes the state after (default out/state_after.json)
    python3 kit.py verify MODULE_DIR --state STATE.json       every stored item's hash is the payload's?
    python3 kit.py demo [MODULE_DIR]                          the sample end to end: build, check, plan, simulate, verify
    python3 kit.py test                                       every test, the nine plants among them

Exit 0 when clean, 1 when something is stale, refused, mismatched or missing, 2 when a step couldn't run.
"""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from r20kit import check as C, plan as P      # noqa: E402
from r20kit.module import Module               # noqa: E402

SAMPLE = os.path.join(HERE, 'modules', 'lantern-mill')


def opt(argv, k, d=None):
    if k not in argv:
        return d
    i = argv.index(k) + 1
    if i == len(argv) or argv[i].startswith('--'):
        raise SystemExit('%s needs a value' % k)
    return argv[i]


def cmd_build(folder):
    m = Module(folder)
    p = m.build()
    rel = os.path.relpath(m.out)
    print('built %s/payload.json: %d handouts, %d characters; Mod scripts %s'
          % (rel, len(p['handouts']), len(p['characters']), ', '.join(sorted(m.mod_scripts()))))
    for h in p['handouts']:
        print('  handout   %-34s %6d chars  %s' % (h['name'], len(h['notes']), P.sha256_text(h['notes'])[:12]))
    for c in p['characters']:
        print('  character %-34s HP %-3s AC %-3s %s' % (c['name'], c['hp'], c['ac'], P.sha256_text(c['bio'])[:12]))
    if m.not_uploaded():
        print('  not uploaded yet: %s (upload the art to your Roll20 library, put each path in module.json "images", rebuild)'
              % ', '.join(m.not_uploaded()))
    return 0


def cmd_check(folder):
    rows = C.check(folder)
    for r in rows:
        print('  %-7s %-26s %s' % r)
    code = C.exit_code(rows)
    print('check: %d rows, %s' % (len(rows), 'all fresh' if code == 0 else 'not current'))
    return code


def _payload(m):
    path = os.path.join(m.out, 'payload.json')
    if not os.path.exists(path):
        raise SystemExit('no %s: build first' % os.path.relpath(path))
    return P.load(path)


def cmd_plan(folder, state_path):
    m = Module(folder)
    payload, state = _payload(m), P.load(state_path)
    plan = P.make_plan(payload, state)
    P.save(os.path.join(m.out, 'plan.json'), plan)
    print(P.describe(plan, payload, state))
    print('wrote %s' % os.path.relpath(os.path.join(m.out, 'plan.json')))
    return 0


def cmd_simulate(folder, state_path, plan_path=None, out=None, dry=False, mangle=None):
    m = Module(folder)
    plan = P.load(plan_path or os.path.join(m.out, 'plan.json'))
    store = P.FakeStore(P.load(state_path), mangle=mangle)
    rep = P.simulate(plan, store, dry=dry)
    print(P.report_text(rep))
    if not dry:
        out = out or os.path.join(m.out, 'state_after.json')
        P.save(out, store.state)
        print('wrote %s (the fake campaign after the apply)' % os.path.relpath(out))
    b = P.bad(rep)
    print('simulate: %d items, %s' % (len(rep['items']), 'clean' if not b else '%d need attention' % len(b)))
    return 1 if b else 0


def cmd_verify(folder, state_path):
    m = Module(folder)
    rows = P.verify(_payload(m), P.load(state_path))
    for r in rows:
        if r[0] != 'OK' or '-v' in sys.argv:
            print('  %-8s %s  %s' % r)
    b = [r for r in rows if r[0] != 'OK']
    print('verify: %d items, %s' % (len(rows), 'every hash matches the payload' if not b else '%d do not match' % len(b)))
    return 1 if b else 0


def cmd_demo(folder):
    m = Module(folder)
    fake = os.path.join(m.dir, m.cfg.get('demo_state', 'fake_state.json'))
    after = os.path.join(m.out, 'state_after.json')
    steps = [('1. build', lambda: cmd_build(folder)), ('2. check', lambda: cmd_check(folder)),
             ('3. dry run against the fake campaign', lambda: cmd_plan(folder, fake)),
             ('4. simulated apply', lambda: cmd_simulate(folder, fake, out=after)),
             ('5. verify the fake campaign after', lambda: cmd_verify(folder, after))]
    for title, fn in steps:
        print('\n== %s ==' % title)
        code = fn()
        if code:
            print('demo: stopped at "%s" (exit %d)' % (title, code))
            return code
    print('\ndemo: generate, dry run, simulated apply and verify all clean')
    return 0


def cmd_new(folder, title, command):
    from r20kit import scaffold
    scaffold.new(folder, title, command)
    print('made %s: edit module.json and the Markdown, then: python3 kit.py build %s' % (folder, folder))
    return 0


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help', 'help'):
        print(__doc__)
        return 0
    c, rest = argv[1], argv[2:]
    folder = rest[0] if rest and not rest[0].startswith('-') else None
    try:
        if c == 'test':
            import unittest
            suite = unittest.defaultTestLoader.discover(os.path.join(HERE, 'tests'), top_level_dir=HERE)
            return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
        if c == 'demo':
            return cmd_demo(folder or SAMPLE)
        if not folder:
            raise SystemExit('%s needs a module folder' % c)
        if c == 'new':
            return cmd_new(folder, opt(rest, '--title', 'Untitled Module'), opt(rest, '--command', 'mod'))
        if c == 'build':
            return cmd_build(folder)
        if c == 'check':
            return cmd_check(folder)
        if c in ('plan', 'simulate', 'verify'):
            st = opt(rest, '--state')
            if not st:
                raise SystemExit('%s needs --state STATE.json' % c)
            if c == 'plan':
                return cmd_plan(folder, st)
            if c == 'verify':
                return cmd_verify(folder, st)
            return cmd_simulate(folder, st, opt(rest, '--plan'), opt(rest, '--out'), '--dry' in rest)
        raise SystemExit('unknown command %r (python3 kit.py --help)' % c)
    except SystemExit as ex:
        if isinstance(ex.code, int):
            return ex.code
        print('kit: %s' % ex, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
