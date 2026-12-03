/* Roll20 module kit: the apply script. Runs in YOUR OWN signed-in Roll20 editor tab, on YOUR OWN campaign, when you run it.
 *
 * It never signs in, stores no credentials and sends nothing anywhere but your campaign, through the editor you already
 * have open. It touches only the handouts and characters a payload or plan names.
 *
 * Paste it into the browser console of the editor tab (app.roll20.net/editor/, signed in as the GM). It adds a file picker
 * at the top left:
 *   - choose out/payload.json  -> snapshot: downloads state.json, what the campaign holds now for this module's handouts
 *                                 and characters (their notes, bios, avatars and default tokens). Changes nothing.
 *   - choose out/plan.json     -> apply: for each handout's notes and character's bio in the plan,
 *                                   1. hashes the live text; it must be the plan's old hash (else STALE: skipped);
 *                                   2. applies the plan's replacements in order; each one's old text must appear exactly
 *                                      once (else REFUSED: skipped, nothing written);
 *                                   3. checks the result's hash is the plan's new hash (else REFUSED);
 *                                   4. writes it, reads it back and hashes it again (MISMATCH if what landed differs).
 *                                 Then each character's avatar, default token and placed tokens: HP on bar 1, AC on bar 2,
 *                                 the payload's image (every page is loaded first). Missing handouts or characters are
 *                                 reported, never created (the builder Mod script creates them).
 * From the console: kitApply.run(plan, {dry: true}) reports and changes nothing; kitApply.run(plan) applies;
 * kitApply.snapshot(payload) returns the state object (and downloads it). window.KIT_DRY = true makes the picker dry.
 *
 * Lifted from an earlier sync script. It uses the editor's own client objects (window.Campaign, updateBlobs,
 * _getLatestBlob), which Roll20 does not document and may change; the builder Mod script's !<command>-refresh is the
 * documented-API way to rewrite notes and bios, without the fingerprint checks. */
(() => {
  'use strict';
  const log = (...a) => console.log('[kit-apply]', ...a);
  const C = () => {
    const c = typeof window !== 'undefined' && window.Campaign;
    if (!c || !c.handouts || !c.characters || !c.pages) throw new Error('window.Campaign not found: run this in the Roll20 editor tab');
    return c;
  };
  const find = (coll, pred) => (coll.models || coll).find(pred);
  const blob = (model, key) => new Promise((resolve) => {        // a stored blob (notes, bio, defaulttoken), or '' if it can't be read
    if (typeof model._getLatestBlob !== 'function') return resolve('');
    try { model._getLatestBlob(key, (v) => resolve(v || '')); } catch (e) { resolve(''); }
  });
  const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
  async function sha256(text) {
    const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return Array.from(new Uint8Array(d)).map((b) => b.toString(16).padStart(2, '0')).join('');
  }
  // how many times s appears in text, overlaps counted ('' is only valid in an empty text): the same rule as the planner
  const occurrences = (text, s) => {
    if (s === '') return text === '' ? 1 : 2;
    let n = 0, i = text.indexOf(s);
    while (i >= 0) { n++; i = text.indexOf(s, i + 1); }
    return n;
  };
  const replaceOnce = (text, old, nw) => { if (old === '') return nw; const i = text.indexOf(old); return text.slice(0, i) + nw + text.slice(i + old.length); };
  const applyEdits = (text, edits) => {
    for (let k = 0; k < edits.length; k++) {
      const e = edits[k], n = occurrences(text, e.old);
      if (n !== 1) return [null, `replacement ${k + 1}: its old text appears ${n} times (must be exactly once): ${JSON.stringify(e.old.slice(0, 60))}`];
      text = replaceOnce(text, e.old, e.new);
    }
    return [text, null];
  };
  const differs = (obj, want) => Object.keys(want).some((k) => String(obj[k] == null ? '' : obj[k]) !== String(want[k]));
  const imgId = (u) => String(u || '').replace(/\/(max|med|thumb|original)\.(webp|png|jpg|jpeg|gif)/, '/*.$2').replace(/\?.*$/, '');
  const model = (camp, kind, name) => find(kind === 'handout' ? camp.handouts : camp.characters, (x) => x.get('name') === name);
  const checkCampaign = (p) => {
    if (p.campaign && typeof window !== 'undefined' && window.campaign_id && String(window.campaign_id) !== String(p.campaign))
      throw new Error(`this is campaign ${window.campaign_id}; the file is for ${p.campaign}`);
  };

  async function loadPage(page) {
    if (typeof page.fullyLoadPage === 'function') {
      const r = page.fullyLoadPage();
      if (r && typeof r.then === 'function') await r;
    }
    for (let i = 0; i < 50 && !(page.thegraphics && page.thegraphics.models); i++) await sleep(100);
    return (page.thegraphics && page.thegraphics.models) || [];
  }

  async function snapshot(payload, opt) {
    opt = opt || {};
    if (!payload || payload.kit_payload !== 1) throw new Error('not a kit payload (make it with: python3 kit.py build <module>)');
    checkCampaign(payload);
    const camp = C();
    const st = { kit_state: 1, campaign: payload.campaign, taken: new Date().toISOString(), handouts: {}, characters: {} };
    for (const h of payload.handouts) {
      const m = model(camp, 'handout', h.name);
      if (m) st.handouts[h.name] = { notes: await blob(m, 'notes') };
    }
    for (const c of payload.characters) {
      const m = model(camp, 'character', c.name);
      if (!m) continue;
      let dt = await blob(m, 'defaulttoken');
      try { dt = dt ? (typeof dt === 'string' ? JSON.parse(dt) : dt) : null; } catch (e) { dt = null; }
      st.characters[c.name] = { bio: await blob(m, 'bio'), avatar: m.get('avatar') || '',
        defaulttoken: dt ? { bar1_value: dt.bar1_value, bar1_max: dt.bar1_max, bar2_value: dt.bar2_value, imgsrc: dt.imgsrc } : null };
    }
    log('snapshot:', Object.keys(st.handouts).length, 'handouts,', Object.keys(st.characters).length, 'characters');
    if (opt.download !== false && typeof document !== 'undefined') {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(st, null, 1)], { type: 'application/json' }));
      a.download = 'state.json'; document.body.appendChild(a); a.click(); a.remove();
    }
    return st;
  }

  async function run(plan, opt) {
    opt = opt || {};
    const dry = !!(opt.dry || (typeof window !== 'undefined' && window.KIT_DRY));
    const wait = opt.readbackDelay == null ? 1500 : opt.readbackDelay;
    if (!plan || plan.kit_plan !== 1 || !Array.isArray(plan.items)) throw new Error('not a kit plan (make it with: python3 kit.py plan <module> --state state.json)');
    checkCampaign(plan);
    const camp = C();
    const report = { dry, items: [], tokens: [], placed: 0 };
    log(dry ? 'DRY RUN: nothing will change' : 'applying', plan.module, 'payload made', plan.payload_made, 'state taken', plan.state_taken);

    const written = [];
    for (const it of plan.items) {
      const r = { kind: it.kind, name: it.name, field: it.field };
      report.items.push(r);
      const m = model(camp, it.kind, it.name);
      if (!m) { r.status = 'MISSING'; continue; }
      const live = await blob(m, it.field), h = await sha256(live);
      if (h === it.new_hash) { r.status = 'already'; continue; }
      if (h !== it.old_hash) { r.status = 'STALE'; r.why = `stored text is ${h.slice(0, 12)}, the plan expects ${String(it.old_hash || '').slice(0, 12)}: it changed since the dry run; snapshot and plan again`; continue; }
      const [text, why] = applyEdits(live, it.edits);
      if (why) { r.status = 'REFUSED'; r.why = why; continue; }
      const got = await sha256(text);
      if (got !== it.new_hash) { r.status = 'REFUSED'; r.why = `the replacements give ${got.slice(0, 12)}, not the plan's new hash ${it.new_hash.slice(0, 12)}`; continue; }
      if (dry) { r.status = 'would apply'; continue; }
      m.updateBlobs({ [it.field]: text });
      written.push([r, m, it]);
    }
    if (written.length) {
      await sleep(wait);   // let the editor store the writes before reading them back
      for (const [r, m, it] of written) {
        r.readback = await sha256(await blob(m, it.field));
        r.status = r.readback === it.new_hash ? 'applied' : 'MISMATCH';
        if (r.status === 'MISMATCH') r.why = `read back ${r.readback.slice(0, 12)} after writing ${it.new_hash.slice(0, 12)}: the campaign stored something else`;
      }
    }

    // avatars, default tokens, placed tokens (lifted from the earlier sync script)
    const chars = [];
    for (const t of plan.tokens || []) {
      const ch = model(camp, 'character', t.character);
      if (!ch) continue;
      chars.push([ch, t]);
      const r = { character: t.character, avatar: false, defaulttoken: false, placed: 0 };
      if (imgId(ch.get('avatar')) !== imgId(t.image)) { r.avatar = true; if (!dry) ch.save({ avatar: t.image }); }
      const dt = await blob(ch, 'defaulttoken');
      if (dt) {
        let tok = null;
        try { tok = typeof dt === 'string' ? JSON.parse(dt) : dt; } catch (e) { tok = null; }
        if (tok && differs(tok, t.bars)) { Object.assign(tok, t.bars); r.defaulttoken = true; if (!dry) ch.updateBlobs({ defaulttoken: JSON.stringify(tok) }); }
      } else r.defaulttoken = 'none set';
      report.tokens.push(r);
    }
    for (const page of camp.pages.models || []) {
      const gs = await loadPage(page);
      for (const [ch, t] of chars) {
        for (const g of gs.filter((x) => x.get('represents') === ch.id)) {
          const now = {};
          Object.keys(t.bars).forEach((k) => { now[k] = g.get(k); });
          if (!differs(now, t.bars)) continue;
          report.placed++;
          report.tokens.find((r) => r.character === t.character).placed++;
          log(`page "${page.get('name')}": ${t.character}`, now, '->', t.bars);
          if (!dry) g.save(t.bars);
        }
      }
    }
    report.items.forEach((r) => log(r.status.padEnd(11), r.kind, JSON.stringify(r.name), r.why || ''));
    const bad = report.items.filter((r) => ['STALE', 'REFUSED', 'MISMATCH', 'MISSING'].includes(r.status));
    log(dry ? 'dry run done' : 'done', bad.length ? `${bad.length} item(s) need attention` : 'all items clean', report);
    return report;
  }

  function picker() {
    const old = document.getElementById('kit-apply-input'); if (old) old.remove();
    const i = document.createElement('input');
    i.type = 'file'; i.accept = '.json,application/json'; i.id = 'kit-apply-input';
    i.title = 'payload.json (snapshot) or plan.json (apply)';
    Object.assign(i.style, { position: 'fixed', top: '4px', left: '4px', zIndex: 100000, background: '#fff', padding: '4px' });
    i.addEventListener('change', () => {
      const f = i.files && i.files[0]; if (!f) return;
      const rd = new FileReader();
      rd.onload = () => {
        let p;
        try { p = JSON.parse(rd.result); } catch (e) { log('not JSON:', e); return; }
        const job = p && p.kit_plan === 1 ? run(p) : snapshot(p);
        job.then((r) => { window.kitApply.last = r; i.remove(); }).catch((e) => log('FAILED:', e));
      };
      rd.readAsText(f);
    });
    document.body.appendChild(i);
    return i;
  }

  const api = { run, snapshot, picker, last: null, _test: { occurrences, applyEdits, sha256 } };
  if (typeof window !== 'undefined') window.kitApply = api;
  if (typeof document !== 'undefined' && document.body) picker();
  log('ready: choose payload.json (snapshot) or plan.json (apply) in the picker at the top left, or call kitApply.run(plan, {dry: true})');
})();
