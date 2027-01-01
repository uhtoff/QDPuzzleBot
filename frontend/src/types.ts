import type { MultiTeamStatus } from "./lib/completeBadge";
export interface Guild {
  id: number;
  guild_snowflake: string | null;
  guild_name: string;
  can_administer: boolean;
  /** The server's "voice channel for every puzzle" setting: the default the
   *  New hunt form starts from, as !hunt and setup do. */
  voice_per_puzzle_default: boolean;
  /** The New hunt form's suggested team name: this server's last one, or null. */
  team_name_suggestion: string | null;
  /** False while the guild still matches the ADMIN tier by role name — the one
   *  state worth a banner. The organiser tier's state deliberately isn't here:
   *  leaving it unpinned is legitimate, and nagging about it would train people
   *  to ignore the banner. */
  admin_tier_pinned: boolean;
}

/** One Discord role, as offered by the guild settings API. `id` is a STRING:
 *  Discord snowflakes are 64-bit and exceed JS's safe integer range. */
export interface GuildRole {
  id: string;
  name: string;
}

/** One authorisation tier's state. `pinned` false means the tier is still
 *  matched by role NAME, so anyone who can create a role can grant it to
 *  themselves — the page warns about that. */
export interface GuildTier {
  pinned: boolean;
  role_ids: string[];
}

export interface GuildSettingsValues {
  discord_bot_channel: string | null;
  drive_parent_id: string | null;
  discord_use_voice_channels: boolean;
  website_url: string | null;
  template_link: string | null;
  /** Hub: category for multi-team hunts' channels ("" = top level). */
  multi_team_category: string;
  /** Category archive channels go at the top of ("" = top level). */
  archive_category: string;
  /** Hub: the emoji names pinned for new team servers, in copy order. */
  setup_emoji: string[];
  /** Hub: how many still emoji a team server is filled up to (0 = pinned only). */
  setup_emoji_fill: number;
  admin_role_ids: string[];
  organiser_role_ids: string[];
}

export interface GuildSettingsResponse {
  guild: { id: number; guild_snowflake: string; guild_name: string };
  settings: GuildSettingsValues;
  tiers: { admin: GuildTier; organiser: GuildTier };
  roles: GuildRole[];
  /** This server's category names, in channel-list order. */
  categories: string[];
  /** This server's custom emoji names. */
  emoji: string[];
  /** A team server linked to a hub: its emoji can be copied from the hub again. */
  can_copy_emoji: boolean;
  your_role_ids: string[];
}

export type GuildSettingsPatch = Partial<GuildSettingsValues>;

export interface GoogleAccountLink {
  email: string;
  linked_at: string | null;
}

export interface User {
  id: number;
  username: string | null;
  global_name: string | null;
  avatar: string | null;
  avatar_url: string | null;
  google_linking_enabled: boolean;
  google_account: GoogleAccountLink | null;
  /** Unlinked, but a Drive revoke from the last unlink failed; unlinking
   *  again retries it. */
  google_revoke_pending?: boolean;
  /** Operator-level access: sees the Load page. */
  is_root?: boolean;
}

export interface HuntSummary {
  uid: string;
  name: string;
  url: string;
  archived: boolean;
  guild_snowflake: number | null;
  guild_name: string | null;
  /** The confirmed team name; null = not set (nothing shown). */
  team_name: string | null;
  start_time: string | null;
  solve_time: string | null;
  /** How many of the hunt's puzzles are solved, and how many it has: the board's own count. */
  solved: number;
  total: number;
  /** When the hunt starts and ends (Unix seconds), as set on the hunt; null = not set. */
  start_timestamp: number | null;
  end_timestamp: number | null;
}

export interface HuntList {
  active: HuntSummary[];
  archived: HuntSummary[];
}

export interface PuzzleTagGroup {
  id: number;
  name: string;
  group_code: string | null;
  is_target_of: boolean;
  edges: string[];
  group_type: string | null;
}

export interface Activity {
  at: string | null;
  author: string | null;
}

export interface ActivityBar {
  chat: number;
  /** Most chat in any one 5-minute slot of the bar: what its height shows. */
  peak: number;
  edited: boolean;
}

// Whole-life activity sparkline: chat counts and sheet-edit flags in up to 36
// bars from unlock to now. Null for solved puzzles.
export interface PuzzleActivity {
  bar_minutes: number;
  /** The hunt's scale: chat in one 5-minute slot that draws a full-height bar. */
  full_chat: number;
  bars: ActivityBar[];
  last_sheet_edit_at: string | null;
}

export interface AdditionalSheet {
  id: number;
  name: string;
  page_id: string | null;
  /** Full link, built by the server from the sheet's own location. */
  url: string | null;
  /** The puzzle's given-answers matching tab: listed, never removed from here. */
  matching?: boolean;
}

/** A working sheet belonging to the hunt rather than to any one puzzle. */
export interface HuntSheet {
  id: number;
  name: string;
  page_id: string | null;
  url: string | null;
}

export interface PuzzleAnswer {
  id: number;
  answer: string;
  position: number;
  /** Deliberately feeds nothing (effective, server-computed). */
  feeds_nothing: boolean;
  /** tag_group ids this answer is placed in (effective). */
  placements: number[];
}

/** One of a puzzle's given answers: a pasted list the puzzle hands out, not its own answers. */
export interface GivenAnswer {
  id: number;
  answer: string;
  position: number;
  feeds_nothing: boolean;
  /** Ids of the minis this answer is placed on, in mini order. Absent from an older server. */
  placed_on?: number[];
}

/** What a priority picker needs beside the priority shown. */
export interface PriorityInfo {
  /** What a person set; null when nobody has. */
  own: string | null;
  /** What it would show if nobody had set it. */
  unset: string;
  /** The lowest it may be set; null when there is no limit. */
  floor: string | null;
  /** The names of what holds it there. */
  floor_from: string[];
}

export interface Puzzle {
  id: number;
  name: string;
  url: string | null;
  channel_id: string | null;
  discord_url: string | null;
  discord_deep_url: string | null;
  /** Full link to this puzzle's sheet, built by the server (null if none). */
  sheet_url: string | null;
  is_meta: boolean;
  meta_kind: "runaround" | "metameta" | "meta" | "capstone" | null;
  is_minimeta: boolean;
  feeds_nothing: boolean;
  status: string | null;
  solved: boolean;
  on_solved_sheet: boolean;
  solution: string | null;
  answers: PuzzleAnswer[];
  /** Absent on a mini (and from an older server). */
  given_answers?: GivenAnswer[];
  expected_answers: number;
  expected_answers_confirmed: boolean;
  /** What it shows: worked out by the server from what it feeds (bot/core/priority.py),
   *  one of "low" to "very high", or "solved". */
  priority: string | null;
  /** Absent from an older server. */
  priority_info?: PriorityInfo;
  puzzle_type: string | null;
  notes: string[];
  start_time: string | null;
  solve_time: string | null;
  last_activity: Activity | null;
  activity: PuzzleActivity | null;
  rounds: PuzzleTagGroup[];
  sheets: AdditionalSheet[];
  /** Which spreadsheet this puzzle's tab is in: a file of its own, a group's
   *  file (with EVERY group whose file it is, oldest first: one file often holds
   *  several), or the hunt's own spreadsheet. Null when it has no sheet. */
  sheet_file?: {
    kind: "own" | "group" | "hunt";
    file_id: string;
    groups: { id: number; name: string }[];
  } | null;
  mini_puzzles: MiniPuzzle[];
  rollup_stale?: boolean;
  rollup_error?: string | null;
  /** Puzzle voice channel (absent on minis, which have none). */
  voice_channel_id: string | null;
  voice_url: string | null;
  voice_count: number;
  /** Puzzle Chat users currently on the puzzle's sheet. */
  presence_count: number;
}

/** A child puzzle (a "mini"): the full puzzle shape, nested under its parent's
 *  `mini_puzzles` instead of listed on the board. */
export interface MiniPuzzle extends Puzzle {
  /** Media ids of the mini's own images (it has no board row to carry them). */
  image_media_ids: number[];
  /** How many given answers the mini expects (null: not set). Absent from an older server. */
  given_expected?: number | null;
  /** False when `given_expected` is a guess. Absent from an older server. */
  given_expected_confirmed?: boolean;
}

export interface BoardGroup {
  tag_group_id: number;
  name: string;
  group_code: string | null;
  /** The synthetic buckets: Unassigned Feeders (id 0) and Feeds Nothing (id -1). Null for a real group. */
  bucket?: "unassigned" | "feeds_nothing" | null;
  puzzles: Puzzle[];
  target_solution: string | null;
  target_solved: boolean;
  num_feeders: number;
  num_solved_feeders: number;
  rollup_stale: boolean;
  rollup_error: string | null;
  source_mode: string;  // "round" | "subtree" | "explicit" (M7)
  group_type: string | null;
  target_puzzle_id: number | null;
  /** Its target's priority, or a plain group's own. Null on a bucket. */
  priority?: string | null;
  priority_info?: PriorityInfo | null;
  /** A target group with a Discord category of its own (false for a meta made
   *  in place, and for target-less groups). Drives Extract vs Fold in Arrange. */
  own_category?: boolean;
  /** Its own page on the hunt site, apart from its target's link; null for none. */
  page_url?: string | null;
  /** The group's file: its link, when a person last edited it, and the names
   *  of every group whose file it is (this one included), oldest first. */
  file_url?: string | null;
  file_edit_at?: string | null;
  file_groups?: string[];
  /** The group's home is a Discord category (false for a meta made in place,
   *  whose home is its target's channel). Says whether a delete takes one. */
  has_category?: boolean;
  /** How many answers this metapuzzle expects to be fed; null = unknown. */
  expected_feeding_answers?: number | null;
  /** False when the expected feeding count is only a guess ("?"). */
  expected_feeding_answers_confirmed?: boolean;
}

export interface HuntDetail {
  hunt: {
    uid: string;
    name: string;
    /** The confirmed team name; null = not set (nothing shown). */
    team_name: string | null;
    url: string;
    archived: boolean;
    is_gated: boolean;
    is_team_hunt: boolean;
    multi_team: MultiTeamStatus | null;
    role_name: string | null;
    guild_snowflake: string | null;
    sheet_url: string | null;
    solved_sheet_url: string | null;
    /** The Meta Matching tab in the hunt's spreadsheet; null until the bot makes it. */
    matching_sheet_url: string | null;
    sheet_mode: "tabs" | "files" | "groups";
    /** The hunt's Drive folder (files mode); null for a tab hunt. */
    drive_folder_url: string | null;
    /** The hunt's general text channel, for naming Discord links in notes. */
    channel_id: string | null;
    can_manage: boolean;
    can_administer: boolean;
    organiser_gate_active: boolean;
    start_timestamp: number | null;
    /** null = no end date. */
    end_timestamp: number | null;
    username: string;
    password: string;
    url_sep: string;
    puzzle_prefix: string;
    /** The hunt's general voice channel. */
    voice_channel_id: string | null;
    voice_url: string | null;
    voice_count: number;
    voice_per_puzzle: boolean;
    /** In a groups hunt: a puzzle with no group is a tab in the hunt's Reference
     *  spreadsheet (true, the default) or gets a spreadsheet of its own. */
    shared_unassigned_sheet?: boolean;
    header_style: "full" | "compact";
    /** Whether the Canvas view is shown (organisers toggle it; new hunts start off). */
    canvas_enabled: boolean;
  };
  summary: { total: number; solved: number };
  board: BoardGroup[];
  // The hunt's own working sheets — those belonging to no puzzle.
  hunt_sheets: HuntSheet[];
  // Ordered create-meta type labels (CREATE_META_TYPES in puzzle_service.py).
  meta_types: string[];
}

export interface ChatAttachment {
  id: string;
  filename: string;
  content_type: string | null;
  size: number;
  url: string | null; // /api/attachments/<id>, or null if not downloaded
}

export interface ChatEmbedField {
  name: string;
  value: string;
  inline: boolean;
}

export interface ChatEmbed {
  title?: string;
  description?: string;
  url?: string;
  color?: number; // Discord embed accent, 0xRRGGBB
  fields?: ChatEmbedField[];
  footer?: string;
}

export interface ChatMessage {
  id: string;
  author_id: string;
  author_name: string;
  author_avatar: string | null;
  kind: number; // 0 human, 1 this-bot, 2 other-bot, 3 command
  content: string;
  embeds: ChatEmbed[];
  reference_id: string | null;
  created_at: string;
  edited_at: string | null;
  attachments: ChatAttachment[];
}

/** A puzzle that has just been solved, carried on its hunt's "board" event. */
export interface SolvedNote {
  puzzle_id: number;
  name: string;
  /** The line the server chose for this solve; also posted in the puzzle's channel. */
  line: string;
  backsolved: boolean;
  by: string | null;
  /** The solver's Discord user id when known: their own dashboard shows no toast. */
  solver_id: number | null;
}

export interface ActivityEvent {
  type: string;
  channel_id?: string;
  guild_id?: number;
  uid?: string;
  at?: string;
  author?: string;
  message?: ChatMessage; // for type === "message" | "message_edit"
  message_id?: string; // for type === "message_delete"
  voice_count?: number; // for type === "voice"; channel_id is the TEXT channel
  presence_count?: number; // for type === "presence"; channel_id is the TEXT channel
  hunt_uid?: string; // for type === "voice" on a hunt's general channel
  media_id?: number; // for type === "markup": the image whose marks changed
  seq?: number; // for type === "markup": this change's number, one more per change to the image
  op?: "upsert" | "delete"; // for type === "markup"
  mark?: MediaMark; // for type === "markup", op "upsert": the mark as saved
  mark_id?: number; // for type === "markup", op "delete"
  client_token?: string; // for type === "markup": echoes the creating tab's token
  solved?: SolvedNote; // for type === "board", when the change is a puzzle entering solved
}

export interface RollupAnswer {
  name: string;
  solution: string | null;
}

export interface RollupAnswers {
  mode: string;
  answers: RollupAnswer[];
}

export type RegionRole = "locates" | "informs";

export interface RegionShape {
  type: "rect";
  /** Normalised 0-1, top-left corner first: [[x1,y1],[x2,y2]].
   *  Normalising is what lets the SVG overlay use these values directly at any
   *  zoom level, and what lets a region survive the image being re-tiled. */
  points: [[number, number], [number, number]];
}

export interface CanvasRegion {
  id: number;
  shape: RegionShape;
  label: string;
  note: string | null;
  /** role is non-null exactly when puzzle_id is; the API rejects a half-set link. */
  puzzle_id: number | null;
  role: RegionRole | null;
}

export type MarkKind = "pen" | "line" | "text" | "stamp" | "piece";

export type EmptyStyle = { [K in keyof MarkStyle]?: never };

export interface MarkStyle {
  colour: string;
  width: number;
  opacity: number;
  arrow: boolean;
}

/** A mark that carries a pen style (every kind but a piece). */
export type StyledMark = MediaMark & { style: MarkStyle };
export function isStyledMark(m: MediaMark): m is StyledMark {
  return m.kind !== "piece";
}

/** What a mark-up editor's "Post to Discord" posts into: an own puzzle image
 *  (goes to that puzzle's channel) or an evidence item (its source's channel). */
export type PostTarget =
  | { kind: "puzzle_image"; puzzleId: number }
  | { kind: "evidence"; evidenceId: number };

/** One purely-visual mark on an image. Coordinates are normalised 0-1, so the
 *  SVG overlay uses them directly at any zoom. */
export interface MediaMark {
  id: number;
  media_id: number;
  kind: MarkKind;
  shape: {
    points: [number, number][]; size?: number; symbol?: string;
    /** A piece's own fields: its image, width, aspect ratio, rotation, lock. */
    media?: number; w?: number; ar?: number; rot?: number; locked?: boolean;
    /** A piece's place in the stack among pieces (higher draws on top); absent = stored order. */
    z?: number;
  };
  /** Empty for a piece, which has no pen style. */
  style: MarkStyle | EmptyStyle;
  text: string | null;
  /** The number of the change that last set this mark, per image and rising;
   *  of two copies, the higher is newer. Absent on a mark not yet saved. */
  seq?: number;
}

export interface PuzzleImage {
  id: number;
  media_id: number;
  media_url: string;
  source_region_id: number | null;
  position: number;
  /** The picture's caption (Discord markdown), or null. */
  caption: string | null;
}

export interface HuntCanvas {
  id: number;
  name: string;
  note: string | null;
  media_id: number;
  regions: CanvasRegion[];
  /** From the media row, so the viewer can size itself and choose a zoom level
   *  before fetching a single tile. Optional only for the vanished-media case. */
  width?: number;
  height?: number;
  tile_status?: "none" | "pending" | "ready" | "failed";
  tile_levels?: number;
}

export interface EvidenceItem {
  id: number;
  source_puzzle_id: number | null;
  source_puzzle_name: string | null;
  // Set instead of the puzzle source when the evidence came from a hunt-level
  // working sheet. At most one of the two is ever non-null.
  source_sheet_id: number | null;
  source_sheet_name: string | null;
  source_region_id: number | null;
  /** Region label, else its canvas's name, else "Canvas (filename)". */
  source_region_name: string | null;
  target_puzzle_id: number | null;
  target_puzzle_name: string | null;
  note: string;
  media_id: number | null;
  media_url: string | null;
  created_at: string | null;
  /** Explicit used mark; null follows the target puzzle being solved. */
  used: boolean | null;
}

export interface TeamHuntSummary {
  uid: string;
  name: string;
  multi_team: { id: number; name: string; completed: boolean; archived: boolean } | null;
  team: string | null;
  archived: boolean;
  team_server: string | null;
  on_server_count: number | null;
  invited_waiting_count: number;
}

export interface TeamHuntMember {
  user_id: string;
  name: string;
  team_role: boolean;
  mod: boolean;
}

export interface TeamHuntInvited {
  user_id: string;
  name: string;
  invited_at: string;
}

export interface TeamHuntHistoryRow {
  at: string;
  user_id: string;
  name: string;
  action: string;
  via: string;
  actor_id: string | null;
  actor_name: string | null;
}

export interface TeamHuntDetail {
  hunt: TeamHuntSummary;
  bot_on_server: boolean;
  team_role_missing: boolean;
  on_server: TeamHuntMember[] | null;
  invited_waiting: TeamHuntInvited[];
  history: TeamHuntHistoryRow[];
}

export interface SetupStatus {
  template_problems: string[];
  already_set_up: string | null;
  existing: {
    hub_id: string;
    roster_role_id: string;
    hunt_name: string;
    hunt_url: string;
    multi_team: { id: number; name: string } | null;
  } | null;
  hunt_uid: string | null;
  hubs: {
    id: string;
    name: string;
    roles: { id: string; name: string }[];
    multi_team_hunts: {
      id: number;
      name: string;
      team_count: number;
      url: string;
      start_timestamp: number | null;
    }[];
  }[];
}

export interface CompleteResult {
  ok: boolean;
  changed: boolean;
  message: string;
}

export interface SetupResult {
  ok: boolean;
  lines: string[];
  error: string | null;
  hunt_uid: string | null;
  invites: string | null;
}

/** A server role a hunt can be moved to; `members` counts people, not bots. */
export interface RoleChoice {
  id: string;
  name: string;
  members: number;
}

/** One hunt on the Hunt admin page: nothing about its puzzles but their number. */
export interface AdminHunt {
  uid: string;
  name: string;
  server: string | null;
  is_gated: boolean;
  role_name: string | null;
  puzzle_count: number;
  archived: boolean;
  is_team_hunt: boolean;
}
