// Runs js/apply.js against a fake campaign built from a state file, the way the browser would, and prints what happened.
//   node tests/apply_js_harness.js PLAN.json STATE.json [mangle|dry]
// Prints JSON: {report, state} where state is the fake campaign after the apply, in the kit's state-file format.
// "dry" runs kitApply.run(plan, {dry: true}). "mangle" makes the fake campaign change what it is given (as a sanitizing store might): every <strong> becomes <b>.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const [planPath, statePath, mode] = process.argv.slice(2);
const plan = JSON.parse(fs.readFileSync(planPath, 'utf8'));
const st = JSON.parse(fs.readFileSync(statePath, 'utf8'));
const mangle = mode === 'mangle' ? (t) => t.split('<strong>').join('<b>').split('</strong>').join('</b>') : null;

function model(attrs, blobs) {
  return {
    id: 'id-' + attrs.name, attrs, blobs,
    get(k) { return this.attrs[k]; },
    save(o) { Object.assign(this.attrs, o); },
    _getLatestBlob(k, cb) { setTimeout(() => cb(this.blobs[k]), 0); },
    updateBlobs(o) { for (const k of Object.keys(o)) this.blobs[k] = (mangle && k !== 'defaulttoken') ? mangle(o[k]) : o[k]; },
  };
}
const handouts = Object.entries(st.handouts).map(([name, h]) => model({ name }, { notes: h.notes }));
const characters = Object.entries(st.characters).map(([name, c]) =>
  model({ name, avatar: c.avatar }, { bio: c.bio, defaulttoken: c.defaulttoken ? JSON.stringify(c.defaulttoken) : '' }));
const tokens = characters.map((ch) => {     // one placed token per character, carrying the stored default token's bars
  const dt = ch.blobs.defaulttoken ? JSON.parse(ch.blobs.defaulttoken) : {};
  return model({ name: ch.attrs.name, represents: ch.id, bar1_value: dt.bar1_value, bar1_max: dt.bar1_max, bar2_value: dt.bar2_value, imgsrc: dt.imgsrc }, {});
});
const page = { get: () => 'Page 1', thegraphics: { models: tokens } };
const window = { Campaign: { handouts: { models: handouts }, characters: { models: characters }, pages: { models: [page] } } };

const ctx = vm.createContext({ window, console: { log: () => {} }, setTimeout, crypto: globalThis.crypto, TextEncoder });
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'js', 'apply.js'), 'utf8'), ctx);

window.kitApply.run(plan, { readbackDelay: 0, dry: mode === 'dry' }).then((report) => {
  const after = { kit_state: 1, campaign: st.campaign, handouts: {}, characters: {} };
  handouts.forEach((h) => { after.handouts[h.attrs.name] = { notes: h.blobs.notes }; });
  characters.forEach((c) => {
    after.characters[c.attrs.name] = { bio: c.blobs.bio, avatar: c.attrs.avatar, defaulttoken: c.blobs.defaulttoken ? JSON.parse(c.blobs.defaulttoken) : null };
  });
  process.stdout.write(JSON.stringify({ report, state: after, placed: tokens.map((t) => t.attrs) }));
}).catch((e) => { console.error(String(e && e.stack || e)); process.exit(2); });
