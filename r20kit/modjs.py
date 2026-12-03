"""The two Roll20 Mod (API) scripts a module ships, as templates. module.py fills in the data.

  <command>_build.js       !<command>-build (GM): makes the handouts, the pages with their maps, walls, doors, GM notes and
                           START boxes, every character with its bio and AC/HP bars, and the PCs' tokens and default tokens.
                           Rerunning it skips what's already built, piece by piece, so a rerun after the art is uploaded
                           adds the maps, tokens and avatars the first run skipped. !<command>-refresh rewrites handout notes and bios from
                           the script's data (no fingerprint check: the apply script is the checked path).
  <command>_encounters.js  !<command> (GM): a menu; !<command> start counts rounds from the turn order and runs each
                           encounter's trigger on the page the players are on (reveal GM-layer tokens, roll them in, read-aloud
                           and GM lines).

Both run in Roll20's own Mod sandbox, inside the GM's campaign, with Roll20's documented Mod API (findObjs, createObj,
sendChat, state). Lifted from the source's builder and encounter scripts; names, pages and numbers come from module.json.
"""

BUILD = r"""
  const SQ = 70;
  const px = (col, size) => (col - 1) * SQ + (SQ / 2) * (size || 1);
  const uploaded = (u) => new RegExp(UPLOADED).test(u || '');
  const chars = {};
  const one = (type, name) => findObjs({ _type: type, name: name })[0];
  const gm = (h) => sendChat(TITLE, '/w gm ' + h);
  const notUploaded = [];
  const img = (key) => { const u = IMG[key]; if (!uploaded(u) && notUploaded.indexOf(key) < 0) notUploaded.push(key); return u; };
  // an avatar is set once, when the character has none: one chosen in Roll20 since is the GM's
  const avatars = [];
  const avatar = (ch, key) => { if (!ch.get('avatar') && uploaded(img(key))) { ch.set('avatar', IMG[key]); avatars.push(ch.get('name')); } };
  const getChar = (key) => {
    if (chars[key]) return chars[key];
    const n = NPC[key];
    let ch = one('character', n.name);
    if (!ch) {
      ch = createObj('character', { name: n.name, inplayerjournals: '', controlledby: '' });
      ch.set('bio', n.bio);
    }
    avatar(ch, n.image);
    chars[key] = ch; return ch;
  };
  const seg = (s) => s[0] === 'h' ? [s[2] * SQ, s[1] * SQ, s[3] * SQ, s[1] * SQ] : [s[1] * SQ, s[2] * SQ, s[1] * SQ, s[3] * SQ];
  const dress = (pg, p) => {
    (p.walls || []).forEach(s => { const [x0, y0, x1, y1] = seg(s);
      createObj('path', { _pageid: pg.id, layer: 'walls', stroke: '#ff4444', stroke_width: 5, fill: 'transparent',
        _path: JSON.stringify([['M', 0, 0], ['L', x1 - x0, y1 - y0]]), left: (x0 + x1) / 2, top: (y0 + y1) / 2, width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) }); });
    (p.doors || []).forEach(d => { const [x0, y0, x1, y1] = seg(d), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      try { createObj('door', { _pageid: pg.id, x: cx, y: -cy, isOpen: false, isLocked: !!d[4], isSecret: false,
        path: { handle0: { x: x0 - cx, y: -(y0 - cy) }, handle1: { x: x1 - cx, y: -(y1 - cy) } } }); } catch (e) { log(e); } });
    (p.notes || []).forEach(n => createObj('text', { _pageid: pg.id, layer: 'gmlayer', text: n[2], font_size: 18, color: '#ffffff',
      left: n[0] * SQ, top: n[1] * SQ }));
  };

  on('chat:message', (msg) => {
    if (msg.type !== 'api' || msg.content.trim() !== '!' + CMD + '-refresh' || !playerIsGM(msg.playerid)) return;
    const n = [];
    HANDOUTS.forEach(h => { const o = one('handout', h.name); if (o) { o.set('notes', h.notes); n.push(h.name); } });
    PCS.forEach(c => { const ch = one('character', c.name); if (ch) { ch.set('bio', c.bio); n.push(c.token); } });
    Object.keys(NPC).forEach(k => { const x = NPC[k], ch = one('character', x.name); if (ch) { ch.set('bio', x.bio); n.push(x.name); } });
    gm('Refreshed: ' + (n.join(', ') || 'nothing (build first)'));
  });

  on('chat:message', (msg) => {
    if (msg.type !== 'api' || msg.content.trim() !== '!' + CMD + '-build' || !playerIsGM(msg.playerid)) return;
    const done = [], missing = [];
    avatars.length = 0;
    HANDOUTS.forEach(h => {
      if (one('handout', h.name)) return;
      const o = createObj('handout', { name: h.name, inplayerjournals: h.players ? 'all' : '', archived: false });
      o.set('notes', h.notes); done.push(h.name);
    });
    PAGES.forEach(p => {
      let pg = one('page', p.name);
      if (!pg) { try { pg = createObj('page', { name: p.name }); } catch (e) { pg = undefined; } }
      if (!pg) { pg = findObjs({ _type: 'page' }).filter(x => /^(New Page|Start)/.test(x.get('name')) && !findObjs({ _type: 'graphic', _pageid: x.id }).length).sort((x, y) => x.get('name').localeCompare(y.get('name')))[0]; if (pg) pg.set('name', p.name); }
      if (!pg) { missing.push(p.name); return; }
      // Each piece is made once, on its own: a page drawn before its art was uploaded gets its map and tokens on a rerun.
      const on = (filter) => findObjs(Object.assign({ _type: 'graphic', _pageid: pg.id }, filter));
      if (uploaded(img(p.image)) && !on({ layer: 'map' }).length) {
        createObj('graphic', { _pageid: pg.id, layer: 'map', imgsrc: IMG[p.image], left: p.width * SQ / 2, top: p.height * SQ / 2, width: p.width * SQ, height: p.height * SQ });
        done.push('the map of ' + p.name);
      }
      const listed = {}, placed = {};
      (p.tokens || []).forEach(t => {
        const key = t[0], col = t[1], row = t[2], layer = t[3];
        const n = NPC[key], ch = getChar(key), sz = n.size || 1;
        if (!uploaded(img(n.image))) return;
        listed[key] = (listed[key] || 0) + 1;
        if (on({ represents: ch.id }).length >= listed[key]) return;   // this NPC's first listed[key] tokens are on the page
        createObj('graphic', { _pageid: pg.id, layer: layer, imgsrc: IMG[n.image], represents: ch.id, name: n.name, showname: true,
          left: px(col, sz), top: px(row, sz), width: SQ * sz, height: SQ * sz,
          bar1_value: n.hp, bar1_max: n.hp, bar2_value: n.ac, showplayers_name: false });
        placed[n.name] = (placed[n.name] || 0) + 1;
      });
      Object.keys(placed).forEach(name => done.push(name + (placed[name] > 1 ? ' x' + placed[name] : '')));
      if (findObjs({ _type: 'path', _pageid: pg.id }).length) return;      // walls, doors, notes and START are drawn
      pg.set({ width: p.width, height: p.height, showgrid: true, snapping_increment: 1, scale_number: 5, scale_units: 'ft' });
      dress(pg, p);
      if (p.start) {
        const b = p.start, w = (b[2] - b[0]) * SQ, h = (b[3] - b[1]) * SQ;
        createObj('path', { _pageid: pg.id, layer: 'map', _path: JSON.stringify([['M', 0, 0], ['L', w, 0], ['L', w, h], ['L', 0, h], ['L', 0, 0]]),
          left: b[0] * SQ + w / 2, top: b[1] * SQ + h / 2, width: w, height: h, stroke: '#ffcc00', stroke_width: 6, fill: 'transparent' });
        createObj('text', { _pageid: pg.id, layer: 'map', text: 'START', font_size: 32, font_family: 'Contrail One', color: '#ffcc00',
          left: b[0] * SQ + w / 2, top: b[1] * SQ - 22 });
      }
      done.push(p.name);
    });
    // the PCs; their tokens on the players' page, in its START spots
    const home = PAGES.find(p => p.name === PLAYER_PAGE), pg1 = home && one('page', home.name);
    PCS.forEach((c, i) => {
      let ch = one('character', c.name);
      if (!ch) {
        ch = createObj('character', { name: c.name, inplayerjournals: 'all', controlledby: '' }); ch.set('bio', c.bio); done.push(c.token);
      }
      avatar(ch, c.image_key);
      const spot = home && (home.pc_spots || [])[i];
      if (!pg1 || !spot || !uploaded(c.image) || findObjs({ _type: 'graphic', _pageid: pg1.id, represents: ch.id }).length) return;
      const tok = createObj('graphic', { _pageid: pg1.id, layer: 'objects', imgsrc: c.image, represents: ch.id, name: c.token, showname: true,
        left: px(spot[0], 1), top: px(spot[1], 1), width: SQ, height: SQ, bar1_value: c.hp, bar1_max: c.hp, bar2_value: c.ac,
        showplayers_name: true, showplayers_bar1: true });
      try { setDefaultTokenForCharacter(ch, tok); } catch (e) { log('default token: ' + e); }
      done.push('the token of ' + c.token);
    });
    if (avatars.length) done.push('avatars for ' + avatars.join(', '));
    if (pg1) Campaign().set('playerpageid', pg1.id);
    gm('Built: ' + (done.join(', ') || 'nothing new')
      + (missing.length ? '. <b>Not enough blank pages.</b> Add pages (New Page 1, 2...) or make pages named exactly: ' + missing.join(', ') : '')
      + (notUploaded.length ? '. <b>Art not uploaded yet</b> (skipped): ' + notUploaded.join(', ') + '. Upload it, fill in module.json, rebuild, reinstall.' : '')
      + '. Hidden tokens start on the GM layer: move them to the token layer when they arrive.');
  });
"""

ENCOUNTERS = r"""
  // HOW ROUNDS ARE COUNTED: !CMD start remembers the token at the top of the turn order; each time it comes back to the
  // top a new round begins and the encounters on the players' page run. If that token leaves the turn order, or you'd
  // rather not use it, !CMD round advances by hand.
  const KEY = 'kit_' + CMD;
  const S = () => { state[KEY] = state[KEY] || { round: 0, anchor: null, lastTop: null }; return state[KEY]; };
  const gm = (html) => sendChat(TITLE, '/w gm ' + html);
  const say = (html) => sendChat(TITLE, '/desc ' + html);
  const pageId = () => Campaign().get('playerpageid');
  const pageName = () => { const p = getObj('page', pageId()); return p ? p.get('name') : ''; };
  const tokens = (filter) => findObjs(Object.assign({ _type: 'graphic', _pageid: pageId() }, filter));
  const getTO = () => { const t = Campaign().get('turnorder'); return t ? JSON.parse(t) : []; };
  const setTO = (to) => Campaign().set('turnorder', JSON.stringify(to));
  const btn = (label, cmd) => '<a href="' + cmd + '">' + label + '</a>';

  // bring hidden tokens onto the map and roll them into the turn order, keeping the current turn on top
  const reveal = (nameStart, initBonus, count) => {
    let list = tokens({ layer: 'gmlayer' }).filter(t => t.get('name').indexOf(nameStart) === 0);
    if (count) list = list.slice(0, count);
    const to = getTO();
    list.forEach(t => { t.set('layer', 'objects'); to.push({ id: t.id, pr: randomInteger(20) + initBonus, custom: '', _pageid: pageId() }); });
    const [cur, ...rest] = to;
    rest.sort((a, b) => b.pr - a.pr);
    setTO(cur ? [cur, ...rest] : rest);
    return list.length;
  };

  const newRound = () => {
    const s = S(); s.round += 1;
    gm('<b>Round ' + s.round + '</b>');
    ENC.filter(e => e.page === pageName() && e.round === s.round).forEach(e => {
      const k = e.reveal ? reveal(e.reveal, e.initiative || 0, e.count || 0) : 0;
      if (e.say) say(e.say);
      gm((e.reveal ? k + ' x ' + e.reveal + ' revealed and rolled into the turn order. ' : '') + (e.gm || ''));
    });
  };

  on('change:campaign:turnorder', () => {
    const s = S(), to = getTO();
    if (!s.anchor || !to.length) return;
    if (!to.some(e => e.id === s.anchor)) { gm('The round marker left the turn order. Use ' + btn('!' + CMD + ' round', '!' + CMD + ' round') + ' to advance rounds by hand, or !' + CMD + ' start again.'); s.anchor = null; return; }
    if (to[0].id === s.anchor && (s.lastTop !== s.anchor || to.length === 1)) newRound();
    s.lastTop = to[0].id;
  });

  on('chat:message', (msg) => {
    if (msg.type !== 'api' || !new RegExp('^!' + CMD + '(\\s|$)').test(msg.content) || !playerIsGM(msg.playerid)) return;
    const arg = msg.content.split(/\s+/).slice(1);
    switch (arg[0]) {
      case 'start': {
        const to = getTO();
        if (!to.length) { gm('Roll initiative first (add tokens to the turn order), then !' + CMD + ' start.'); return; }
        state[KEY] = { round: 0, anchor: to[0].id, lastTop: null };
        newRound(); state[KEY].lastTop = to[0].id;
        gm('Tracking rounds from <b>' + (to[0].custom || (getObj('graphic', to[0].id) || { get: () => '?' }).get('name')) + '</b> on ' + pageName() + '.');
        break;
      }
      case 'round': newRound(); break;
      case 'stop': state[KEY] = { round: 0, anchor: null, lastTop: null }; gm('Round tracking stopped.'); break;
      default:
        gm('<b>' + TITLE + '</b> (' + pageName() + ', round ' + S().round + ')<br>' +
           btn('Start combat', '!' + CMD + ' start') + ' ' + btn('Next round', '!' + CMD + ' round') + ' ' + btn('Stop', '!' + CMD + ' stop') + '<br>' +
           ENC.filter(e => e.page === pageName()).map(e => 'Round ' + e.round + ': ' + (e.reveal || '') + ' ' + (e.gm || '')).join('<br>'));
    }
  });
"""


def script(header, data, body):
    import json
    out = header.rstrip('\n') + '\n' + "on('ready', () => {\n"
    for k, v in data.items():
        out += '  const %s = %s;\n' % (k, json.dumps(v, ensure_ascii=False))
    return out + body + '});\n'
