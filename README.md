# Roll20 module kit

Build a Roll20 game from files: handouts and character bios from Markdown, maps and tokens, an encounter script and a GM script. The kit fingerprints everything it sends, so a dry run shows exactly which handouts and bios would change, and a hash check afterwards proves what landed.

The kit makes the files. **You apply them**, in your own signed-in Roll20 tab, on your own campaign, after reading the dry run. The kit never signs in, stores no credentials and never automates a login.

**Status:** Two live trials on Roll20 (Dec 2026): the builder places the map and every token, and text, avatars, default tokens and placed tokens apply and verify through the file picker. Everything is also tested offline, against a fake campaign: the real `apply.js` runs in a test harness. Try it first on a throwaway campaign, and please open an issue with what you find.

Python 3 standard library only. Node is used by one test if it is installed; nothing else needs it.

## Quick start

```sh
python3 kit.py demo                    # the sample module, end to end, offline: the fastest way to see it work
```

1. **Make a module.** `python3 kit.py new modules/my-module --title "My Module" --command mymod`, then edit `module.json` and the Markdown. (Or copy `modules/lantern-mill`, the sample.)
2. **Build it.** `python3 kit.py build modules/my-module` writes `out/payload.json` and two Mod scripts. The first time in a campaign: paste `out/mymod_build.js` and `out/mymod_encounters.js` into the campaign's Mod (API) Scripts page and type `!mymod-build` in chat as GM. That creates the handouts, pages, characters and tokens.
3. **Dry-run it.** Open your campaign's editor, paste `js/apply.js` into the browser console and choose `out/payload.json` in the picker at the top left. It downloads `state.json` (what your campaign holds now) and changes nothing. Then `python3 kit.py plan modules/my-module --state state.json` prints every handout and bio that would change, with its old hash, new hash and a diff, and every placed token that would change, with its old and new values. It also writes `out/plan.json`.
4. **Apply it.** Read the dry run. Paste `js/apply.js` again and choose `out/plan.json`. It changes only items whose stored text still has the old hash, makes the plan's small replacements, and reads each one back. Placed tokens change only as the dry run listed them, and never lose their current HP.
5. **Verify it.** Take a fresh snapshot (choose `out/payload.json` again), then run `python3 kit.py verify modules/my-module --state state.json`. Every item should match the payload's hash.

`python3 kit.py check modules/my-module` tells you whether `out/` is still what your sources build. `python3 kit.py test` runs every test.

---

## Reference

### What the kit makes

| File | What it is | Where it goes |
|---|---|---|
| `out/payload.json` | Every handout's notes and every character's bio, AC, HP and token image, with fingerprints (SHA-256) of the sources it was built from | Read by `apply.js` (snapshot) and by `plan`, `verify` and `check` |
| `out/<command>_build.js` | The builder Mod script. `!<command>-build` creates the handouts, the pages (map, walls, doors, GM notes, START box), every character with its bio, avatar and AC/HP bars, and the PCs' tokens and default tokens. Running it again skips anything already built, piece by piece: after you upload the art, rebuild and reinstall, a rerun adds the maps, tokens and avatars the first run skipped, and never sets an avatar a character already has. `!<command>-refresh` rewrites notes and bios with no fingerprint checks. | The campaign's Mod (API) Scripts page |
| `out/<command>_encounters.js` | The encounter Mod script. `!<command>` shows a menu. `!<command> start` counts rounds from the turn order and runs each encounter on the players' page: it reveals GM-layer tokens, rolls them into the turn order, and posts the read-aloud and GM lines. | The campaign's Mod (API) Scripts page |
| `out/plan.json` | The dry run: for each item, the old hash, the new hash and the replacements | Read by `apply.js` (apply) |

Mod scripts need a Roll20 subscription that includes them (Pro at the time of writing). `apply.js` runs in the editor and does not need Mod scripts.

### The commands

| Command | Does |
|---|---|
| `new DIR [--title T] [--command c]` | Writes a starter module that builds as it stands |
| `build DIR` | Writes `out/`: the payload and both Mod scripts |
| `check DIR` | Compares `out/` with a fresh build: `FRESH`, `STALE` (names the handout or character), `MISSING`. Also flags a payload whose recorded source fingerprints are old, and art that isn't uploaded yet. Exit code 0, 1 or 2. |
| `plan DIR --state S` | The dry run against a snapshot. Writes `out/plan.json`. |
| `simulate DIR --state S [--plan P] [--out A] [--dry]` | The apply, offline, against a fake stored-state file. It mirrors `apply.js` step for step (the Node test proves they agree). |
| `verify DIR --state S` | Checks that every stored item's hash is the payload's |
| `demo [DIR]` | Runs build, check, plan, simulate and verify on the sample (or `DIR`) using its fake state file |
| `test` | Runs every test, including the ten plants |

### module.json

Every name, page, campaign and path lives here. The kit itself knows no adventure.

| Key | Meaning |
|---|---|
| `title`, `command` | The module's name and its chat command (`!<command>-build`, `!<command>`); lower-case letters and digits only |
| `campaign` | Optional campaign number. If set, `apply.js` refuses to run in any other campaign, or where it can't read the page's campaign number. |
| `images` | Key → Roll20 library path (the part after `image_base`), or a full URL. `UPLOAD:path/to/file.png` marks art you haven't uploaded yet: the builder skips it and says so, and so does the plan ("art not uploaded"): avatars and token images stay as they are. Only a Roll20 library URL (`https://files.d20.io/images/…`) counts as uploaded, for the builder and the plan alike. Roll20 stores uploads as WebP; the trials used each image's `thumb.webp` URL, the size Roll20's Mod API asks for. |
| `gm_script` | `{name, source}`: the GM script handout, made from a whole Markdown file |
| `handouts` | `[{name, source, section?, players}]`. `section` (e.g. `"### The Wisps"`) takes only the text under that heading. |
| `pcs` | `[{source, image}]`. Each sheet needs a `## Who: Class 3 (Subclass)` heading, `**AC** n` and `**Hit Points** n`. The character is named `Who (Class 3, Subclass)`. The build stops and names the file if any of these is missing. |
| `npcs` | `{key: {name, image, ac, hp, size, note}}`. `npc_note` is appended to every NPC bio. |
| `pages` | `[{name, image, width, height, tokens: [[npc, col, row, layer]], start: [x0,y0,x1,y1], pc_spots, walls, doors, notes}]`. `col` and `row` count squares from 1; `start`, `walls`, `doors` and `notes` measure squares from the top-left corner at 0. A wall is `["h", y, x0, x1]` or `["v", x, y0, y1]`; a door is the same with a final `locked` flag. |
| `player_page` | The page the players start on, where the PC tokens go |
| `encounters` | `[{page, round, reveal, initiative, count, say, gm}]`. On that page at that round, reveal GM-layer tokens whose names start with `reveal`. |

### The fingerprints, the dry run and the apply

- **Fingerprint**: the SHA-256 of the text as the editor reads it (UTF-8). The same function runs in Python and in the browser. Text a Mod script stored (the builder's handouts and bios) comes back URL-encoded, `%3Cp%3E…`; a text that starts with an encoded `<` is decoded first (`decodeURIComponent`, else `unescape`), so it hashes as the payload does. Text the editor writes comes back plain, and a plain text that merely contains a `%` is never decoded.
- **Snapshot** (`state.json`): the notes of the handouts the payload names, the bio, avatar and default-token bars of the characters it names, and each token placed for those characters on any page (its page, its current and max HP, AC and image). Nothing else is read. A text that can't be read stops the snapshot with an error; it is never recorded as empty.
- **Plan**: for each item, its status (`change`, `same` or `missing`), the old hash, the new hash and the replacements. For each placed token, its old and new max HP, AC and image, and its current HP, which the apply leaves alone. A replacement is `{old, new}`. Replacements are applied in order, and each `old` must appear exactly once in the text at the moment it is applied (overlapping matches count). The planner keeps them small: just the changed span plus enough context to be unique, at least 16 characters.
- **Apply**: everything is read before anything is written, so a read that fails stops the run with nothing written. Then, for each item:
  1. The live hash must be the plan's old hash. If not, the item is `STALE`: it changed in Roll20 after the dry run, so it is skipped.
  2. The replacements are applied. If any `old` doesn't appear exactly once, the item is `REFUSED` and nothing is written.
  3. The result must have the plan's new hash. If not, the item is `REFUSED`.
  4. The text is written, read back and hashed again. If the read-back hash differs, the item is `MISMATCH`: the campaign stored something other than what was sent.
  
  An item that already has the new hash is reported as `already`. Missing handouts or characters are reported and never created. Then come the avatars and default tokens (HP on bar 1, AC on bar 2, and the payload's image) and the placed tokens the plan lists. Each changes only if it still holds what the dry run saw; otherwise it is `STALE` and left alone, and the report says which. A placed token gets the payload's max HP, AC and image; its current HP is the game's and is never changed. A token placed after the snapshot isn't in the plan and isn't touched. An image is compared as a picture: Roll20 adds a query of its own to every token's image (`thumb.webp?1234567`) and stores avatars at another size, so neither counts as a change.
- **A read that never answers**: a blob read Roll20 doesn't answer within 20 seconds stops the run with an error, before anything is written.
- **Verify**: a fresh snapshot against the payload. `OK` means the stored hash is the payload's; an avatar, default token or placed token whose bars or image differ from the payload is a `MISMATCH`.

### Tests and plants

`python3 kit.py test` runs:

- the sample end to end;
- a property test of the replacement planner;
- `js/apply.js` itself in Node against a fake campaign, checked against the Python mirror;
- the builder Mod script in Node against a fake Mod sandbox: its bios and notes are the payload's, and with art uploaded, on a first build or a rerun, it places every token and sets the default tokens and avatars once;
- ten planted faults, each of which must be caught:
  - **stale section**: a section edited in the campaign after the dry run is refused as `STALE`, and verify flags it. In the other form, a source section edited after the build makes `check` report the payload `STALE` and name the handout.
  - **replacement appears twice**: a plan whose `old` text appears twice is `REFUSED`, and nothing is written.
  - **hash mismatch after apply**: a store that changes what it is given (here, `<strong>` rewritten to `<b>`) is caught as `MISMATCH` by the read-back, and again by verify.
  - **stale placed token**: a placed token's AC changed in the campaign after the dry run is `STALE` and left alone, and verify flags it.
  - **unreadable campaign**: an editor whose blob reader throws, or has none, stops the snapshot and the apply with an error and nothing written, even when the failing read comes after the texts were read.
  - **unknown campaign**: a file for one campaign refuses to run where the page's campaign number can't be read, or is another.
  - **encoded text**: a campaign whose texts a Mod script stored URL-encoded (by `escape` or `encodeURIComponent`) snapshots, plans and verifies as unchanged, and an older draft stored that way applies as it does stored plain.
  - **art not uploaded**: the dry run says so, and the apply leaves avatars and token images as they are while the bars still change; uploaded art is still planned and applied.
  - **stale avatar or default token**: one changed in the campaign after the dry run is `STALE` and left alone.
  - **image query**: token images that differ only by Roll20's query plan no change, apply without `STALE`, and verify.

### The sample

`modules/lantern-mill` is a short placeholder adventure written for this kit: two scenes, three PCs, one map and one encounter. `draw_map.py` draws its map with the kit's standard-library PNG painter. `draw_tokens.py` draws its five placeholder tokens the same way. `make_fake_state.py` writes `fake_state.json`, a pretend campaign built from an older draft, so the demo's dry run has three text changes and one placed token to show. Corla's placed token is wounded, and the apply raises her max HP while leaving her current HP alone. Its art is marked `UPLOAD:` in `module.json`: upload the map and tokens to your Roll20 library and put each library path in `images`.

### Roll20's Terms of Service

`js/apply.js` runs in **your own signed-in session, on your own campaign, when you run it**. It reads and writes only the handouts and characters a payload or plan names, and the tokens that represent those characters. It does no scraping, no crawling, no logins and no unattended runs. The Mod scripts use Roll20's documented Mod API inside your campaign. `apply.js` uses the editor's own client objects (`window.Campaign`, `updateBlobs`, `_getLatestBlob`). These are not a documented API and may change. If they do, `!<command>-refresh` from the builder Mod script is the documented way to rewrite notes and bios, though without the fingerprint checks. Read Roll20's Terms of Service yourself before you use either.

### Limits

- The Markdown converter covers what handouts use: headings, paragraphs, bold, italic, code, links, nested lists, pipe tables, blockquotes and rules. Anything else comes through as escaped paragraph text. A link is made only to a web, mail or relative address, its URL escaped; any other (`javascript:`, `data:`) stays as escaped text.
- The map painter draws flat shapes only. Use it for placeholders.
- Not yet tried live: the snapshot's download of `state.json`. The second trial ran the picker in a browser driven by an automation extension, where no download reached the disk, so each snapshot's state was saved from the page (`kitApply.last`) instead.
- Once in the trial, Roll20 showed "Something Went Wrong" right after `!<command>-build` drew a page's walls and door. A refresh cleared it, and the map was right.
- Roll20 may rewrite HTML when it stores it. If that happens, the first apply reports `MISMATCH` for that item. Take a fresh snapshot, plan again and apply: the plan will be made from what Roll20 actually stores.

## Licence

MIT. See `LICENSE`.
