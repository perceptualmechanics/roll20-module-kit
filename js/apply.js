/* Roll20 module kit: the apply script. Runs in YOUR OWN signed-in Roll20 editor tab, on YOUR OWN campaign, when you run it.
 *
 * It never signs in, stores no credentials and sends nothing anywhere but your campaign, through the editor you already
 * have open. It touches only the handouts and characters a payload or plan names.
 *
 * Paste it into the browser console of the editor tab (app.roll20.net/editor/, signed in as the GM). It adds a file picker
 * at the top left:
 *   - choose out/payload.json  -> snapshot: downloads state.json, what the campaign holds now for this module's handouts
 *                                 and characters (their notes, bios, avatars and default tokens) and every token placed
 *                                 for those characters, on every page. Changes nothing.
 *   - choose out/plan.json     -> apply. Everything is read before anything is written, so a read that fails stops the
 *                                 run with nothing written. For each handout's notes and character's bio in the plan,
 *                                   1. hashes the live text; it must be the plan's old hash (else STALE: skipped);
 *                                   2. applies the plan's replacements in order; each one's old text must appear exactly
 *                                      once (else REFUSED: skipped, nothing written);
 *                                   3. checks the result's hash is the plan's new hash (else REFUSED);
 *                                   4. writes it, reads it back and hashes it again (MISMATCH if what landed differs).
 *                                 Then the avatars and default tokens (HP on bar 1, AC on bar 2, the payload's image,
 *                                 unless that art isn't uploaded) and the placed tokens (max HP, AC and image) the plan
 *                                 lists, each only where it still holds the plan's old values (else STALE). A placed
 *                                 token's current HP is never changed. Missing handouts, characters and tokens are reported, never created (the
 *                                 builder Mod script creates them).
 * Text a Mod script stored comes back URL-encoded; it's read decoded, so it hashes as the payload does.
 * If the file names a campaign, it runs only in that campaign, and refuses when this page's campaign can't be read.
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
  // Text a Mod script stores (obj.set('notes', html)) comes back URL-encoded; text the editor writes comes back plain.
  // Stored HTML only starts with an encoded '<' when it was encoded, and a plain text that merely contains a '%' is left alone.
  const ENCODED = /^%3C/i;
  const decode = (v) => { try { return decodeURIComponent(v); } catch (e) { return unescape(v); } };
  // A stored blob (notes, bio, defaulttoken); a really empty one reads as ''. A read that can't be made is an error, never
  // '': an unreadable text taken for an empty one would plan, and then apply, a whole new text over what is really there.
  // A read Roll20 never answers (a dropped connection) is an error too, after ms: a run must stop, not hang.
  const READ_TIMEOUT = 20000;   // far longer than any read the trials saw, which answered within a second
  const blob = (model, key, ms) => new Promise((resolve, reject) => {
    const fail = (why) => reject(new Error(`can't read the ${key} of "${model.get('name')}": ${why}`));
    const timer = setTimeout(() => fail(`no answer in ${ms / 1000} s`), ms);
    const text = (v) => (key !== 'defaulttoken' && typeof v === 'string' && ENCODED.test(v) ? decode(v) : v);
    try { model._getLatestBlob(key, (v) => { clearTimeout(timer); resolve(v == null ? '' : text(v)); }); }
    catch (e) { clearTimeout(timer); fail(e && e.message || String(e)); }
  });
  const reader = (opt) => (model, key) => blob(model, key, opt.readTimeout || READ_TIMEOUT);
  const parse = (dt) => { try { return dt ? (typeof dt === 'string' ? JSON.parse(dt) : dt) : null; } catch (e) { return null; } };
  const BAD = ['STALE', 'REFUSED', 'MISMATCH', 'MISSING'];
  // what the apply may set on a placed token: its current HP (bar1_value) belongs to the game being played
  const PLACED = ['bar1_max', 'bar2_value', 'imgsrc'];
  const pick = (g, keys) => Object.fromEntries(keys.map((k) => [k, g.get(k)]));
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
  // an avatar or token image is the same picture at any size and with any query Roll20 adds (thumb.webp?1234567)
  const imgId = (u) => String(u || '').replace(/\/(max|med|thumb|original)\.(webp|png|jpg|jpeg|gif)/, '/*.$2').replace(/\?.*$/, '');
  const differs = (obj, want) => Object.keys(want).some((k) => {
    const val = (v) => (k === 'imgsrc' ? imgId(v) : String(v == null ? '' : v));
    return val(obj[k]) !== val(want[k]);
  });
  const model = (camp, kind, name) => find(kind === 'handout' ? camp.handouts : camp.characters, (x) => x.get('name') === name);
  const checkCampaign = (p) => {
    if (!p.campaign) return;
    const here = typeof window !== 'undefined' && window.campaign_id;
    if (!here) throw new Error(`the file is for campaign ${p.campaign} and this page's campaign number can't be read: refusing to run`);
    if (String(here) !== String(p.campaign)) throw new Error(`this is campaign ${here}; the file is for ${p.campaign}`);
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
    const camp = C(), read = reader(opt);
    const st = { kit_state: 1, campaign: payload.campaign, taken: new Date().toISOString(), handouts: {}, characters: {}, placed: [] };
    const ids = new Map();
    for (const h of payload.handouts) {
      const m = model(camp, 'handout', h.name);
      if (m) st.handouts[h.name] = { notes: await read(m, 'notes') };
    }
    for (const c of payload.characters) {
      const m = model(camp, 'character', c.name);
      if (!m) continue;
      ids.set(m.id, c.name);
      const dt = parse(await read(m, 'defaulttoken'));
      st.characters[c.name] = { bio: await read(m, 'bio'), avatar: m.get('avatar') || '',
        defaulttoken: dt ? { bar1_value: dt.bar1_value, bar1_max: dt.bar1_max, bar2_value: dt.bar2_value, imgsrc: dt.imgsrc } : null };
    }
    for (const page of camp.pages.models || []) {
      for (const g of await loadPage(page)) {
        const name = ids.get(g.get('represents'));
        if (name) st.placed.push({ page: page.get('name'), page_id: page.id, id: g.id, character: name, ...pick(g, ['bar1_value', ...PLACED]) });
      }
    }
    log('snapshot:', Object.keys(st.handouts).length, 'handouts,', Object.keys(st.characters).length, 'characters,', st.placed.length, 'placed tokens');
    if (opt.download !== false && typeof document !== 'undefined') {
      // The link is clicked off the page: Roll20 opens a link clicked on its page in a new tab, so one put on the
      // page never saves (live: Chrome blocked it as a pop-up, or opened state.json as a tab).
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify(st, null, 1)], { type: 'application/json' }));
      a.download = 'state.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 0);   // the download holds the blob from the click on
    }
    return st;
  }

  async function run(plan, opt) {
    opt = opt || {};
    const dry = !!(opt.dry || (typeof window !== 'undefined' && window.KIT_DRY));
    const wait = opt.readbackDelay == null ? 1500 : opt.readbackDelay;
    if (!plan || plan.kit_plan !== 1 || !Array.isArray(plan.items)) throw new Error('not a kit plan (make it with: python3 kit.py plan <module> --state state.json)');
    checkCampaign(plan);
    const camp = C(), read = reader(opt);
    const report = { dry, items: [], tokens: [], placed: [] };
    log(dry ? 'DRY RUN: nothing will change' : 'applying', plan.module, 'payload made', plan.payload_made, 'state taken', plan.state_taken);

    // Every read comes before any write: a read that fails rejects here, with nothing written.
    const textWrites = [], tokenWrites = [], placedWrites = [];
    for (const it of plan.items) {
      const r = { kind: it.kind, name: it.name, field: it.field };
      report.items.push(r);
      const m = model(camp, it.kind, it.name);
      if (!m) { r.status = 'MISSING'; continue; }
      const live = await read(m, it.field), h = await sha256(live);
      if (h === it.new_hash) { r.status = 'already'; continue; }
      if (h !== it.old_hash) { r.status = 'STALE'; r.why = `stored text is ${h.slice(0, 12)}, the plan expects ${String(it.old_hash || '').slice(0, 12)}: it changed since the dry run; snapshot and plan again`; continue; }
      const [text, why] = applyEdits(live, it.edits);
      if (why) { r.status = 'REFUSED'; r.why = why; continue; }
      const got = await sha256(text);
      if (got !== it.new_hash) { r.status = 'REFUSED'; r.why = `the replacements give ${got.slice(0, 12)}, not the plan's new hash ${it.new_hash.slice(0, 12)}`; continue; }
      if (dry) { r.status = 'would apply'; continue; }
      textWrites.push([r, m, it, text]);
    }

    // the avatars and default tokens the plan lists, each only if it still holds the plan's old value
    for (const t of plan.tokens || []) {
      if (!t.old) continue;                       // not in the campaign at the dry run: its bio is reported MISSING
      const ch = model(camp, 'character', t.character);
      // a plan's label ('art not uploaded', 'none set') is reported as it is; false, nothing to change, as null
      const r = { character: t.character, avatar: typeof t.avatar === 'string' ? t.avatar : null,
        defaulttoken: typeof t.defaulttoken === 'string' ? t.defaulttoken : null };
      report.tokens.push(r);
      if (t.avatar === true) {
        const live = ch && ch.get('avatar');
        if (!ch) r.avatar = 'MISSING';
        else if (imgId(live) === imgId(t.image)) r.avatar = 'already';
        else if (imgId(live) !== imgId(t.old.avatar)) r.avatar = 'STALE';
        else if (dry) r.avatar = 'would apply';
        else tokenWrites.push([r, 'avatar', ch, t]);
      }
      if (t.defaulttoken === true) {
        const tok = ch ? parse(await read(ch, 'defaulttoken')) : null;
        if (!tok) r.defaulttoken = 'MISSING';
        else if (!differs(tok, t.bars)) r.defaulttoken = 'already';
        else if (differs(tok, t.old.defaulttoken)) r.defaulttoken = 'STALE';
        else if (dry) r.defaulttoken = 'would apply';
        else tokenWrites.push([r, 'defaulttoken', ch, t, Object.assign(tok, t.bars)]);
      }
    }

    // the placed tokens the plan lists, each only if it still holds the plan's old values
    const pages = new Map();
    for (const p of (plan.placed || []).filter((x) => x.status === 'change')) {
      const r = { page: p.page, id: p.id, character: p.character };
      report.placed.push(r);
      const page = find(camp.pages, (x) => x.id === p.page_id);
      if (page && !pages.has(page.id)) pages.set(page.id, await loadPage(page));
      const g = page && pages.get(page.id).find((x) => x.id === p.id);
      if (!g) { r.status = 'MISSING'; r.why = 'no longer on its page'; continue; }
      const now = pick(g, PLACED);
      if (!differs(now, p.new)) { r.status = 'already'; continue; }
      if (differs(now, p.old)) { r.status = 'STALE'; r.why = 'its max HP, AC or image changed since the dry run; snapshot and plan again'; continue; }
      if (dry) { r.status = 'would apply'; continue; }
      placedWrites.push([r, g, p]);
    }

    if (!dry) {
      for (const [, m, it, text] of textWrites) m.updateBlobs({ [it.field]: text });
      for (const [, k, ch, t, tok] of tokenWrites) {
        if (k === 'avatar') ch.save({ avatar: t.image }); else ch.updateBlobs({ defaulttoken: JSON.stringify(tok) });
      }
      for (const [, g, p] of placedWrites) g.save(p.new);
      if (textWrites.length || tokenWrites.length) await sleep(wait);   // let the editor store the writes before reading them back
      for (const [r, m, it] of textWrites) {
        r.readback = await sha256(await read(m, it.field));
        r.status = r.readback === it.new_hash ? 'applied' : 'MISMATCH';
        if (r.status === 'MISMATCH') r.why = `read back ${r.readback.slice(0, 12)} after writing ${it.new_hash.slice(0, 12)}: the campaign stored something else`;
      }
      for (const [r, k, ch, t] of tokenWrites) {
        if (k === 'avatar') r.avatar = imgId(ch.get('avatar')) === imgId(t.image) ? 'applied' : 'MISMATCH';
        else r.defaulttoken = differs(parse(await read(ch, 'defaulttoken')) || {}, t.bars) ? 'MISMATCH' : 'applied';
      }
      for (const [r, g, p] of placedWrites) r.status = differs(pick(g, PLACED), p.new) ? 'MISMATCH' : 'applied';
    }
    report.items.forEach((r) => log(r.status.padEnd(11), r.kind, JSON.stringify(r.name), r.why || ''));
    report.tokens.forEach((r) => [['avatar', 'avatar'], ['defaulttoken', 'default token']].forEach(([k, label]) => {
      if (r[k]) log(r[k].padEnd(11), label, JSON.stringify(r.character));
    }));
    report.placed.forEach((r) => log(r.status.padEnd(11), 'placed', JSON.stringify(r.character), `on "${r.page}"`, r.why || ''));
    const bad = [...report.items, ...report.placed].filter((r) => BAD.includes(r.status))
      .concat(report.tokens.filter((r) => BAD.includes(r.avatar) || BAD.includes(r.defaulttoken)));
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
