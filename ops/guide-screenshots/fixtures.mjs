// Invented "Midnight Carnival Hunt" used for the user-guide screenshots.
// Everything here is fictional. The shapes mirror frontend/src/types.ts and
// bot/web/data.py (build_board is ported in buildBoard below).

export const HUNT_UID = "midnight-carnival";
export const GUILD_ID = 1;
export const ORIGIN = "https://dashboard.example";

const MIN = 60 * 1000;

// Small deterministic PRNG so the sparklines are the same on every run.
function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

// Fixed instant so regenerating gives identical pictures (a few hours into the hunt).
export const FIXED_NOW = Date.parse("2026-12-03T23:30:00Z");

const PRIORITIES = ["low", "medium", "high", "very high"];
const everyPuzzle = (board) => {
  const byId = new Map();
  for (const g of board) for (const p of g.puzzles) for (const x of [p, ...p.mini_puzzles]) byId.set(x.id, x);
  return [...byId.values()];
};

/** Set what every puzzle and group on *board* shows, from what was set by hand (`ownPuzzle`,
 *  `ownGroup`: id to priority or null). bot/core/priority.py's rule, for the shapes this hunt
 *  has: no loops, no plain group given a target, nothing kept after its metas were solved. */
export function applyPriorities(board, ownPuzzle, ownGroup) {
  const rank = (p) => PRIORITIES.indexOf(p);
  const highest = (list, none) => list.reduce((a, b) => (rank(b) > rank(a) ? b : a), list[0] ?? none);
  const byId = new Map(everyPuzzle(board).map((p) => [p.id, p]));
  const parentOf = new Map([...byId.values()].flatMap((p) => p.mini_puzzles.map((m) => [m.id, p.id])));
  const groups = new Map(board.filter((g) => g.bucket == null).map((g) => [g.tag_group_id, g]));
  const groupShows = (id) => ownGroup.get(id) ?? "medium";
  const shown = new Map();

  const work = (pid) => {
    if (shown.has(pid)) return shown.get(pid);
    const p = byId.get(pid);
    const own = ownPuzzle.get(pid) ?? null;
    const tagged = p.rounds.filter((r) => groups.has(r.id) && !r.is_target_of);
    const targetOf = (r) => byId.get(groups.get(r.id).target_puzzle_id);
    const fed = tagged.filter((r) => r.edges.includes("feeds")).map(targetOf).filter(Boolean);
    if (parentOf.has(pid)) fed.push(byId.get(parentOf.get(pid)));
    const follows = new Set(fed.filter((t) => !t.solved));
    if (tagged.length === 1 && tagged[0].edges.includes("informs")) {
      const t = targetOf(tagged[0]);
      if (t && !t.solved) follows.add(t);
    }
    const plain = tagged.filter((r) => !groups.get(r.id).target_puzzle_id).map((r) => groups.get(r.id));
    const held = [
      ...[...follows].map((t) => [work(t.id).open, t.name]),
      ...plain.filter((g) => rank(groupShows(g.tag_group_id)) > rank("medium")).map((g) => [groupShows(g.tag_group_id), g.name]),
    ];
    const unneeded = fed.length > 0 && follows.size === 0;
    const floor = held.length ? highest(held.map(([v]) => v)) : null;
    const unset = floor ?? (unneeded ? "low" : highest(plain.map((g) => groupShows(g.tag_group_id)), "medium"));
    const open = floor ? highest([floor, own ?? floor]) : unneeded ? "low" : own ?? unset;
    const r = {
      open,
      priority: p.solved ? "solved" : open,
      priority_info: {
        own, unset, floor: p.solved ? null : floor,
        floor_from: p.solved ? [] : [...new Set(held.filter(([v]) => v === floor).map(([, n]) => n))].sort(),
      },
    };
    shown.set(pid, r);
    return r;
  };

  for (const g of board) for (const top of g.puzzles) for (const p of [top, ...top.mini_puzzles]) {
    const { priority, priority_info } = work(p.id);
    Object.assign(p, { priority, priority_info });
  }
  for (const g of groups.values()) {
    const t = byId.get(g.target_puzzle_id);
    Object.assign(g, t
      ? { priority: t.priority, priority_info: t.priority_info }
      : { priority: groupShows(g.tag_group_id), priority_info: { own: ownGroup.get(g.tag_group_id) ?? null, unset: "medium", floor: null, floor_from: [] } });
  }
}

export function buildFixtures(now = FIXED_NOW) {
  const iso = (msAgo) => new Date(now - msAgo).toISOString();
  const ago = (min) => iso(min * MIN);
  const huntStart = 5.5 * 60; // minutes ago (18:00 start, "now" is 23:30)

  let answerId = 1000;
  const mkAnswer = (answer, position, placements = [], feeds_nothing = false) => ({
    id: answerId++, answer, position, feeds_nothing, placements,
  });

  // --- groups -------------------------------------------------------------
  const G = { midway: 11, bigtop: 12, sideshow: 13, ringmaster: 14 };
  const groupDefs = [
    { id: G.midway, name: "The Midway", group_code: "QWMZKA", target_puzzle_id: 101, type: "Metapuzzle" },
    { id: G.bigtop, name: "The Big Top", group_code: "BKTSUY", target_puzzle_id: 102, type: "Metapuzzle" },
    { id: G.sideshow, name: "Sideshow Alley", group_code: "HTRBNE", target_puzzle_id: 103, type: "Metapuzzle" },
    { id: G.ringmaster, name: "The Ringmaster's Secret", group_code: "LXDPVO", target_puzzle_id: 104, type: "Capstone" },
  ];
  const groupInfo = Object.fromEntries(groupDefs.map((g) => [g.id, g]));
  const roundOf = (gid, edges, isTarget = false) => ({
    id: gid,
    name: groupInfo[gid].name,
    group_code: groupInfo[gid].group_code,
    is_target_of: isTarget,
    target_puzzle_id: groupInfo[gid].target_puzzle_id,
    edges,
    group_type: groupInfo[gid].type,
  });

  // --- puzzles ------------------------------------------------------------
  const puzzles = [];
  const sheet = (id) => `https://docs.google.com/spreadsheets/d/carnival-sheet-${id}/edit`;
  function mk(id, name, o = {}) {
    const solved = !!o.solution || (o.answers?.length ?? 0) > 0 && !!o.solved;
    const p = {
      id,
      name,
      url: `https://midnight-carnival.example/puzzles/${name.toLowerCase().replace(/[^a-z]+/g, "-")}`,
      channel_id: String(900000000000000000 + id),
      discord_url: `https://discord.com/channels/1/${900000000000000000 + id}`,
      discord_deep_url: `discord://-/channels/1/${900000000000000000 + id}`,
      sheet_url: sheet(id),
      is_meta: !!o.is_meta,
      meta_kind: null,
      is_minimeta: false,
      feeds_nothing: !!o.feeds_nothing,
      status: o.status ?? "unstarted",
      solved: !!o.solved,
      on_solved_sheet: false,
      solution: o.solution ?? null,
      answers: o.answers ?? [],
      expected_answers: o.expected ?? 1,
      expected_answers_confirmed: true,
      priority: o.priority ?? null,    // what was set by hand, until applyPriorities
      puzzle_type: o.type ?? null,
      notes: o.notes ?? [],
      start_time: o.solved || o.status !== "unstarted" ? ago(o.startedAgo ?? 200) : null,
      solve_time: o.solved ? ago(o.solvedAgo ?? 60) : null,
      last_activity: o.lastAgo != null ? { at: ago(o.lastAgo), author: o.lastBy ?? "Juno" } : null,
      activity: null,
      rounds: o.rounds ?? [],
      sheets: o.sheets ?? [],
      mini_puzzles: o.minis ?? [],
      voice_channel_id: o.voice ? String(800000000000000000 + id) : null,
      voice_url: o.voice ? `https://discord.com/channels/1/${800000000000000000 + id}` : null,
      voice_count: o.voice ?? 0,
      mini_of: null,
    };
    // activity sparkline for unsolved, started puzzles
    if (!p.solved && o.startedAgo != null) {
      const span = o.startedAgo;
      const n = Math.max(1, Math.min(36, Math.ceil(span / 5)));
      const r = rng(id * 7919);
      const barMin = span / n;
      const bars = [];
      const intensity = o.intensity ?? 0.4;
      for (let i = 0; i < n; i++) {
        const burst = Math.sin((i / n) * Math.PI * (1.5 + (id % 3))) * 0.5 + 0.5;
        const rate = r() < 0.25 ? 0 : intensity * burst * r();
        const chat = Math.round(rate * barMin);
        // busiest 5 minutes of the bar: a burst carries most of a short bar
        bars.push({ chat, peak: Math.min(chat, Math.round(rate * 5 * (1 + r() * 2))), edited: r() < 0.35 });
      }
      p.activity = {
        bar_minutes: barMin,
        full_chat: 5,
        bars,
        last_sheet_edit_at: ago(o.sheetEditAgo ?? Math.min(span, 12)),
      };
    }
    puzzles.push(p);
    return p;
  }

  const SOLVED = { solved: true, status: "solved" };

  // The Midway feeders
  mk(1, "Ring Toss", { ...SOLVED, solution: "HOOPLA", startedAgo: 280, solvedAgo: 190, lastAgo: 190,
    answers: [mkAnswer("HOOPLA", 0, [G.midway])], rounds: [roundOf(G.midway, ["feeds"])] });
  mk(2, "Hall of Mirrors", { ...SOLVED, solution: "REFLECTION", startedAgo: 270, solvedAgo: 120, lastAgo: 120,
    answers: [mkAnswer("REFLECTION", 0, [G.midway])],
    rounds: [roundOf(G.midway, ["feeds"]), roundOf(G.ringmaster, ["informs"])] });
  mk(3, "Cotton Candy Colours", {
    status: "in progress", priority: "high", type: "colour logic", voice: 2, startedAgo: 95, lastAgo: 2, lastBy: "Pip",
    intensity: 0.7, sheetEditAgo: 1,
    notes: [
      "The grid is **6x6** and every row uses each colour once. Rows 2 and 5 look like *spun sugar* colours.",
      "Pip: the ✓ on the title page means *start from the bottom-left*, not top-left. Price board photo is in the images.",
    ],
    sheets: [{ id: 501, name: "Colour grid scratch", page_id: null, url: "https://docs.google.com/spreadsheets/d/carnival-scratch-3/edit" }],
    rounds: [roundOf(G.midway, ["feeds"])] });
  mk(4, "Guess Your Weight", { status: "stuck", priority: "medium", type: "estimation", startedAgo: 150, lastAgo: 34, lastBy: "Rowan",
    intensity: 0.35, sheetEditAgo: 40, rounds: [roundOf(G.midway, ["feeds"])] });
  mk(5, "Duck Pond", { status: "needs extraction", priority: "medium", type: "wordplay", startedAgo: 130, lastAgo: 11, lastBy: "Otter",
    intensity: 0.5, sheetEditAgo: 9, rounds: [roundOf(G.midway, ["feeds"])] });
  mk(6, "Strongman's Bell", { status: "unstarted", rounds: [roundOf(G.midway, ["feeds"])] });

  // The Two-Headed Coin: two answers, one on each of two metas
  mk(9, "The Two-Headed Coin", {
    ...SOLVED, expected: 2, startedAgo: 240, solvedAgo: 75, lastAgo: 75, lastBy: "Sable",
    solution: "HEADS",
    answers: [mkAnswer("HEADS", 0, [G.sideshow]), mkAnswer("TAILS", 1, [G.midway])],
    rounds: [roundOf(G.sideshow, ["feeds"]), roundOf(G.midway, ["feeds"])],
  });

  // The Big Top (solved group)
  const bigTop = [
    [21, "Trapeze Artists", "CATCH"], [22, "Clown Car", "SQUEEZE"],
    [23, "Lion Tamer", "COURAGE"], [24, "Tightrope", "BALANCE"],
  ];
  bigTop.forEach(([id, name, ans], i) => mk(id, name, {
    ...SOLVED, solution: ans, startedAgo: 320 - i * 10, solvedAgo: 250 - i * 25, lastAgo: 250 - i * 25,
    answers: [mkAnswer(ans, 0, [G.bigtop])], rounds: [roundOf(G.bigtop, ["feeds"])],
  }));

  // Sideshow Alley
  const miniNames = ["The Tower", "The Moon", "The Star", "The Wheel", "The Hermit"];
  const minis = miniNames.map((name, i) => {
    const solved = i === 0 || i === 2;
    const sol = i === 0 ? "RUIN" : i === 2 ? "HOPE" : null;
    return {
      id: 311 + i, name, solved, solution: sol,
      answers: sol ? [{ id: answerId++, answer: sol, position: 0, feeds_nothing: false, placements: [] }] : [],
      expected_answers: 1, expected_answers_confirmed: true,
      channel_id: String(900000000000000000 + 311 + i), image_media_ids: [],
      // A child comes in the full puzzle shape (the ordinary drawer opens on one).
      url: i === 1 ? "https://midnight-carnival.example/puzzles/fortune/the-moon" : null,
      discord_url: `https://discord.com/channels/1/${900000000000000000 + 311 + i}`,
      discord_deep_url: `discord://-/channels/1/${900000000000000000 + 311 + i}`,
      sheet_url: `${sheet(31)}#gid=${3110 + i}`,
      is_meta: false, meta_kind: null, is_minimeta: false, feeds_nothing: false,
      status: solved ? "solved" : i === 1 ? "in progress" : "unstarted",
      on_solved_sheet: false, priority: i === 1 ? "high" : "medium", puzzle_type: "Mini",
      notes: i === 1 ? ["The phases run **waning to waxing**, so read the card right to left.",
                        "Juno: the craters spell something in Braille, photo is in the images."] : [],
      start_time: null, solve_time: null, last_activity: null, activity: null,
      rounds: [], mini_puzzles: [],
      sheets: i === 1 ? [{ id: 511, name: "Moon phases scratch", page_id: null, url: "https://docs.google.com/spreadsheets/d/carnival-scratch-312/edit" }] : [],
      voice_channel_id: null, voice_url: null, voice_count: 0, mini_of: 31,
    };
  });
  const fortune = mk(31, "Fortune Teller's Cards", {
    status: "in progress", priority: "medium", type: "Minimeta", startedAgo: 110, lastAgo: 6, lastBy: "Juno",
    intensity: 0.45, sheetEditAgo: 5, minis, rounds: [roundOf(G.sideshow, ["feeds"])],
  });
  fortune.is_minimeta = true;
  mk(32, "Sword Swallower", { status: "in progress", priority: "low", type: "crossword-ish", startedAgo: 60, lastAgo: 17, lastBy: "Rowan",
    intensity: 0.3, sheetEditAgo: 15, rounds: [roundOf(G.sideshow, ["feeds"])] });
  mk(33, "The Bearded Cipher", { status: "unstarted", rounds: [roundOf(G.sideshow, ["feeds"])] });

  // Metas (targets)
  mk(101, "The Midway", { is_meta: true, status: "unstarted", priority: "high", rounds: [roundOf(G.midway, [], true)] });
  mk(102, "The Big Top", { ...SOLVED, is_meta: true, solution: "SPOTLIGHT", startedAgo: 200, solvedAgo: 30, lastAgo: 30, lastBy: "Mabel",
    answers: [mkAnswer("SPOTLIGHT", 0, [])], rounds: [roundOf(G.bigtop, [], true)] });
  mk(103, "Sideshow Alley", { is_meta: true, status: "unstarted", rounds: [roundOf(G.sideshow, [], true)] });
  mk(104, "The Ringmaster's Secret", { is_meta: true, status: "unstarted", rounds: [roundOf(G.ringmaster, [], true)] });

  // Unassigned / feeds nothing
  mk(41, "Ticket Booth", { ...SOLVED, solution: "ADMIT ONE", startedAgo: 300, solvedAgo: 280, lastAgo: 280,
    answers: [mkAnswer("ADMIT ONE", 0, [])] });
  mk(42, "Lost Property", { status: "in progress", priority: "low", type: "ciphers", startedAgo: 45, lastAgo: 8, lastBy: "Otter",
    intensity: 0.25, sheetEditAgo: 6 });
  mk(43, "Welcome to the Carnival", { ...SOLVED, feeds_nothing: true, solution: "STEP RIGHT UP", startedAgo: 330, solvedAgo: 315, lastAgo: 315,
    answers: [mkAnswer("STEP RIGHT UP", 0, [], true)] });

  // derive meta_kind like data.derive_meta_kind (all ours are meta / capstone)
  for (const p of puzzles) {
    if (!p.is_meta) continue;
    const tgt = p.rounds.find((r) => r.is_target_of);
    p.meta_kind = tgt.group_type === "Capstone" ? "capstone" : "meta";
  }

  // --- board (port of build_board) ---------------------------------------
  function buildBoard() {
    const groups = new Map();
    const order = [];
    const ensure = (id, name, code, bucket = null) => {
      if (!groups.has(id)) {
        const gi = groupInfo[id] ?? {};
        groups.set(id, {
          tag_group_id: id, name, group_code: code, bucket, puzzles: [],
          target_solution: null, target_solved: false, num_feeders: 0, num_solved_feeders: 0,
          rollup_stale: false, rollup_error: null, source_mode: "round",
          group_type: gi.type ?? null, target_puzzle_id: gi.target_puzzle_id ?? 0,
          own_category: !!gi.target_puzzle_id, has_category: !!gi.target_puzzle_id,
          expected_feeding_answers: id === G.midway ? 8 : id === G.bigtop ? 4 : id === G.sideshow ? 4 : null,
          expected_feeding_answers_confirmed: true,
        });
        order.push(id);
      }
      return groups.get(id);
    };
    for (const puz of puzzles) {
      for (const r of puz.rounds) {
        const g = ensure(r.id, r.name, r.group_code);
        g.puzzles.push(puz);
        if (r.is_target_of) { g.target_solved = puz.solved; g.target_solution = puz.solution; }
        else { g.num_feeders++; if (puz.solved) g.num_solved_feeders++; }
      }
      const eligible = new Set(puz.rounds.filter((r) => r.edges.includes("feeds") && r.target_puzzle_id > 0).map((r) => r.id));
      if (!puz.is_meta && (puz.feeds_nothing || puz.answers.some((a) => a.feeds_nothing))) {
        const g = ensure(-1, "Feeds Nothing", null, "feeds_nothing");
        g.puzzles.push(puz); g.num_feeders++; if (puz.solved) g.num_solved_feeders++;
      }
      // A puzzle in a plain group (no target) is not unassigned (placements.is_unassigned).
      const inPlainGroup = puz.rounds.some((r) => !(r.target_puzzle_id > 0));
      const unassigned = !puz.is_meta && !inPlainGroup && (puz.answers.length === 0
        ? puz.expected_answers !== 0 && eligible.size === 0 && !puz.feeds_nothing
        : puz.answers.some((a) => !a.feeds_nothing && !a.placements.some((x) => eligible.has(x))));
      if (unassigned) {
        const g = ensure(0, "Unassigned Feeders", null, "unassigned");
        g.puzzles.push(puz); g.num_feeders++; if (puz.solved) g.num_solved_feeders++;
      }
    }
    const rank = (gid) => {
      if (gid <= 0) return 0;
      const gt = groupInfo[gid].type;
      const solved = groups.get(gid).target_solved;
      if (gt === "Capstone") return solved ? 9 : 4;
      return solved ? 8 : 3;
    };
    return order.sort((a, b) => rank(a) - rank(b) || (a <= 0 ? -a + b * 0 : a) - (b <= 0 ? -b : b))
      .map((id) => groups.get(id));
  }
  const board = buildBoard();
  applyPriorities(board, new Map(everyPuzzle(board).map((p) => [p.id, p.priority])), new Map());
  const total = puzzles.filter((p) => !p.is_meta || true).length;
  const solved = puzzles.filter((p) => p.solved).length;

  const hunt = {
    uid: HUNT_UID,
    name: "Midnight Carnival Hunt",
    url: "https://midnight-carnival.example",
    archived: false,
    is_gated: true,
    is_team_hunt: false,
    multi_team: null,
    role_name: "Midnight Carnival",
    guild_snowflake: "100000000000000001",
    sheet_url: "https://docs.google.com/spreadsheets/d/carnival-reference",
    solved_sheet_url: null,
    matching_sheet_url: "https://docs.google.com/spreadsheets/d/carnival-reference/edit#gid=55",
    sheet_mode: "files",
    drive_folder_url: "https://drive.google.com/drive/folders/carnival-folder",
    channel_id: "900000000000000000",
    can_manage: true,
    can_administer: true,
    organiser_gate_active: true,
    start_timestamp: Date.UTC(2026, 11, 3, 18, 0) / 1000,
    end_timestamp: Date.UTC(2026, 11, 5, 18, 0) / 1000,
    username: "quarantine-team",
    password: "carousel-42",
    url_sep: "-",
    puzzle_prefix: "",
    voice_channel_id: "800000000000000000",
    voice_url: "https://discord.com/channels/1/800000000000000000",
    voice_count: 3,
    voice_per_puzzle: true,
    header_style: "compact",
    canvas_enabled: true,
  };

  const detail = {
    hunt,
    summary: { total, solved },
    board,
    hunt_sheets: [{ id: 701, name: "Hunt-wide scratch pad", page_id: null, url: "https://docs.google.com/spreadsheets/d/carnival-hunt-scratch/edit" }],
    meta_types: ["Metapuzzle", "Group", "Capstone", "Runaround", "Round"],
  };

  const hunts = {
    active: [
      { uid: HUNT_UID, name: "Midnight Carnival Hunt", url: hunt.url, archived: false, guild_snowflake: 100000000000000001,
        guild_name: "Quarantine Decrypters", team_name: null, start_time: iso(huntStart * MIN), solve_time: null,
        solved, total, start_timestamp: hunt.start_timestamp, end_timestamp: hunt.end_timestamp },
      { uid: "teapot-trials", name: "Teapot Trials (practice)", url: "https://teapot-trials.example", archived: false, guild_snowflake: 100000000000000001,
        guild_name: "Quarantine Decrypters", team_name: "Team Kettle", start_time: iso(26 * 60 * MIN), solve_time: null,
        solved: 3, total: 8, start_timestamp: Math.floor((now - 26 * 60 * MIN) / 1000), end_timestamp: null },
    ],
    archived: [
      { uid: "harbour-lights", name: "Harbour Lights Hunt", url: "https://harbour-lights.example", archived: true, guild_snowflake: 100000000000000001,
        guild_name: "Quarantine Decrypters", team_name: null, start_time: iso(220 * 24 * 60 * MIN), solve_time: iso(219 * 24 * 60 * MIN),
        solved: 34, total: 36, start_timestamp: Math.floor((now - 220 * 24 * 60 * MIN) / 1000), end_timestamp: Math.floor((now - 218 * 24 * 60 * MIN) / 1000) },
      { uid: "winter-fair", name: "Winter Puzzle Fair", url: "https://winter-puzzle-fair.example", archived: true, guild_snowflake: 100000000000000001,
        guild_name: "Quarantine Decrypters", team_name: null, start_time: iso(330 * 24 * 60 * MIN), solve_time: iso(329 * 24 * 60 * MIN),
        solved: 18, total: 22, start_timestamp: Math.floor((now - 330 * 24 * 60 * MIN) / 1000), end_timestamp: Math.floor((now - 328 * 24 * 60 * MIN) / 1000) },
    ],
  };

  const me = {
    id: 1, username: "mabel", global_name: "Mabel", avatar: null,
    avatar_url: `${ORIGIN}/api/avatars/mabel.svg`,
    google_linking_enabled: false, google_account: null, is_root: false,
  };

  const guilds = [{
    id: GUILD_ID, guild_snowflake: "100000000000000001", guild_name: "Quarantine Decrypters",
    can_administer: true, voice_per_puzzle_default: true, admin_tier_pinned: true,
  }];

  const avatarColours = { Mabel: "#845ef7", Juno: "#339af0", Pip: "#f76707", Rowan: "#20c997", Otter: "#e64980", Sable: "#495057" };

  return { puzzles, board, detail, hunts, me, guilds, hunt, avatarColours, G, groupDefs, now, ago, iso };
}
