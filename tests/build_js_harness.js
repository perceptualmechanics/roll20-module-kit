// Runs builder Mod scripts (out/<command>_build.js) against a fake Roll20 Mod sandbox, the way the campaign would, and
// prints every object they made.
//   node tests/build_js_harness.js BUILD.js COMMAND... [-- BUILD2.js COMMAND...]
// Each COMMAND is typed in chat by the GM, in order (e.g. !mill-build !mill-refresh). After a --, the next script
// replaces the last in the same campaign, as reinstalling a rebuilt script does. Prints JSON:
// {objects: [{id, type, props}], chat: [text], playerpageid}. props holds what the script set, with a character's
// default token (from setDefaultTokenForCharacter) as props.defaulttoken, the token's props at that moment.
'use strict';
const fs = require('fs');
const vm = require('vm');

const runs = process.argv.slice(2).join('\n').split(/\n--\n/).map((r) => r.split('\n'));
const objects = [], chat = [];
let handlers = {};
let next = 1, playerpageid = null;

function obj(type, props) {
  const o = {
    id: `${type}-${next++}`, type, props: { ...props },
    get(k) { return k === '_type' ? type : k === '_id' || k === 'id' ? this.id : this.props[k]; },
    set(k, v) { if (typeof k === 'object') Object.assign(this.props, k); else this.props[k] = v; },
  };
  objects.push(o);
  return o;
}
const matches = (o, filter) => Object.entries(filter).every(([k, v]) => o.get(k) === v);
const sandbox = {
  on: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn); },
  findObjs: (filter) => objects.filter((o) => matches(o, filter)),
  getObj: (type, id) => objects.find((o) => o.type === type && o.id === id),
  createObj: (type, props) => obj(type, props),
  sendChat: (who, text) => chat.push(text),
  playerIsGM: () => true,
  setDefaultTokenForCharacter: (ch, tok) => ch.set('defaulttoken', { ...tok.props }),
  Campaign: () => ({ get: () => playerpageid, set: (k, v) => { if (k === 'playerpageid') playerpageid = v; } }),
  randomInteger: (n) => n,
  log: () => {},
  state: {},
};
const ctx = vm.createContext(sandbox);
for (const [buildPath, ...commands] of runs) {
  handlers = {};
  vm.runInContext(fs.readFileSync(buildPath, 'utf8'), ctx);
  (handlers.ready || []).forEach((fn) => fn());
  for (const content of commands) (handlers['chat:message'] || []).forEach((fn) => fn({ type: 'api', content, playerid: 'gm' }));
}
process.stdout.write(JSON.stringify({ objects: objects.map(({ id, type, props }) => ({ id, type, props })), chat, playerpageid }));
