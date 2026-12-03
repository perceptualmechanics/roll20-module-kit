// Runs js/apply.js against a fake campaign built from a state file, the way the browser would, and prints what happened.
//   node tests/apply_js_harness.js apply PLAN.json STATE.json [--dry] [--mangle] [--encoded HOW] [--unreadable [KEY] | --no-reader | --silent KEY] [--campaign N]
//   node tests/apply_js_harness.js snapshot PAYLOAD.json STATE.json [--encoded HOW] [--unreadable | --no-reader | --silent KEY] [--campaign N]
// Prints JSON: {report or snapshot, error, state}, where state is the fake campaign afterwards, in the kit's state-file
// format, and error is the message if the run stopped (with state showing what, if anything, it wrote first).
//   --dry         kitApply.run(plan, {dry: true})
//   --mangle      the campaign changes what it is given (as a sanitizing store might): every <strong> becomes <b>
//   --unreadable  the editor's blob reader throws (only for blob KEY, if given, e.g. defaulttoken); --no-reader  it has none
//   --silent KEY  the editor's blob reader never answers for blob KEY (its callback never fires); reads time out at 0.1 s
//   --page        a Roll20 page to run in (a fake document). As Roll20's does, it opens a link clicked on the page in a
//                 new tab, so such a link never saves; prints each download saved, and each link opened instead
//   --campaign N  this page is campaign N (otherwise its campaign number can't be read)
//   --encoded HOW the notes and bios are stored URL-encoded, as a Mod script leaves them: HOW is escape or uri
//                 (encodeURIComponent). What apply.js writes is stored plain, as the editor stores it.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const [cmd, filePath, statePath, ...flags] = process.argv.slice(2);
const flag = (f) => flags.includes(f);
const file = JSON.parse(fs.readFileSync(filePath, 'utf8'));
const st = JSON.parse(fs.readFileSync(statePath, 'utf8'));
const value = (f) => { const v = flags[flags.indexOf(f) + 1]; return flag(f) && v && !v.startsWith('--') ? v : null; };
const unreadable = flag('--unreadable') && (value('--unreadable') || true);    // true: every blob; a key: that blob only
const silent = value('--silent');
const encode = { escape, uri: encodeURIComponent }[value('--encoded')] || ((t) => t);
const mangle = flag('--mangle') ? (t) => t.split('<strong>').join('<b>').split('</strong>').join('</b>') : null;

function model(id, attrs, blobs) {
  const m = {
    id, attrs, blobs,
    get(k) { return this.attrs[k]; },
    save(o) { Object.assign(this.attrs, o); },
    _getLatestBlob(k, cb) {
      if (unreadable === true || unreadable === k) throw new Error('the blob store is unreachable');
      if (k !== silent) setTimeout(() => cb(this.blobs[k]), 0);
    },
    updateBlobs(o) { for (const k of Object.keys(o)) this.blobs[k] = (mangle && k !== 'defaulttoken') ? mangle(o[k]) : o[k]; },
  };
  if (flag('--no-reader')) delete m._getLatestBlob;
  return m;
}
const handouts = Object.entries(st.handouts).map(([name, h]) => model('handout-' + name, { name }, { notes: encode(h.notes) }));
const characters = Object.entries(st.characters).map(([name, c]) =>
  model('character-' + name, { name, avatar: c.avatar }, { bio: encode(c.bio), defaulttoken: c.defaulttoken ? JSON.stringify(c.defaulttoken) : '' }));
const pages = [];
for (const t of st.placed || []) {
  let page = pages.find((p) => p.id === t.page_id);
  if (!page) { page = { id: t.page_id, attrs: { name: t.page }, get(k) { return this.attrs[k]; }, thegraphics: { models: [] } }; pages.push(page); }
  const { id, page: _p, page_id: _i, character, ...bars } = t;
  page.thegraphics.models.push(model(id, { name: character, represents: 'character-' + character, ...bars }, {}));
}
const window = { Campaign: { handouts: { models: handouts }, characters: { models: characters }, pages: { models: pages } } };
const campaign = value('--campaign');
if (campaign) window.campaign_id = campaign;

// a page, for --page: elements are plain objects; a link's click saves its blob, unless the link is on the page
const saved = [], opened = [], blobs = new Map();
const onPage = (e) => { for (let p = e.parent; p; p = p.parent) if (p === document.body) return true; return false; };
const element = (tag) => ({ tag, style: {}, children: [], addEventListener() {},
  appendChild(c) { this.children.push(c); c.parent = this; return c; },
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null; },
  click() { if (this.tag !== 'a') return; if (onPage(this)) opened.push(this.href); else saved.push({ download: this.download, blob: blobs.get(this.href) }); } });
const document = flag('--page') ? { body: element('body'), createElement: element, getElementById: () => null } : undefined;
const URLs = { createObjectURL: (b) => { const u = 'blob:' + blobs.size; blobs.set(u, b); return u; }, revokeObjectURL: () => {} };
const ctx = vm.createContext({ window, document, URL: URLs, Blob, console: { log: () => {} }, setTimeout, clearTimeout, crypto: globalThis.crypto, TextEncoder });
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'js', 'apply.js'), 'utf8'), ctx);

function after() {
  const out = { kit_state: 1, campaign: st.campaign, handouts: {}, characters: {}, placed: [] };
  handouts.forEach((h) => { out.handouts[h.attrs.name] = { notes: h.blobs.notes }; });
  characters.forEach((c) => {
    out.characters[c.attrs.name] = { bio: c.blobs.bio, avatar: c.attrs.avatar, defaulttoken: c.blobs.defaulttoken ? JSON.parse(c.blobs.defaulttoken) : null };
  });
  for (const p of pages) for (const g of p.thegraphics.models) {
    const { name, represents, ...bars } = g.attrs;
    out.placed.push({ page: p.attrs.name, page_id: p.id, id: g.id, character: name, ...bars });
  }
  return out;
}

const page = async () => (document ? { opened, saved: await Promise.all(saved.map(async (x) => ({ download: x.download, text: await x.blob.text() }))) } : {});
const job = cmd === 'snapshot' ? window.kitApply.snapshot(file, { download: !!document, readTimeout: 100 })
  : window.kitApply.run(file, { readbackDelay: 0, readTimeout: 100, dry: flag('--dry') });
job.then((r) => ({ [cmd === 'snapshot' ? 'snapshot' : 'report']: r, error: null }), (e) => ({ error: String(e && e.message || e) }))
  .then(async (o) => process.stdout.write(JSON.stringify({ ...o, ...(await page()), state: after() })));
