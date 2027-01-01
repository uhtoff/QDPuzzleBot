import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { subscribeActivity } from "./hooks/activityStream";
import { applyMarkupChange, mergeFetched, patchMark, pendingMark, pendingToken, replaceMark, settleMark, withMark, withoutMark, type MarkPatch, type MarkPayload, type MarkupChange } from "./lib/markupCache";
import { onAuthLost } from "./queryClient";
import type { GivenOp } from "./lib/givenMatching";
import type { ChangeTypePreview, ChangeTypeResult, OnTarget } from "./lib/changeType";
import type {
  AdminHunt,
  RoleChoice, ActivityEvent, GivenAnswer, BoardGroup, CanvasRegion, ChatMessage, EvidenceItem, Guild, GuildSettingsPatch, GuildSettingsResponse, HuntCanvas, HuntDetail, HuntList, MarkStyle, MediaMark, PuzzleImage, RegionRole, RegionShape, RollupAnswers, CompleteResult, SetupResult, SetupStatus, TeamHuntDetail, TeamHuntSummary, User } from "./types";
import type { LoadPanel, LoadServer } from "./lib/loadChart";
import type { SiteInfo } from "./lib/siteInfo";
import { withEvidenceUsed } from "./lib/evidenceUsed";
import { cutShortPrompt } from "./lib/answers";
import { withPriorityApplied } from "./lib/priority";
import { notifyError } from "./util";

function csrfToken(): string {
  return document.cookie.match(/(?:^|; )csrf_token=([^;]*)/)?.[1] ?? "";
}

/** Wrap fetch with credentials so the session cookie is always sent. */
/** A successful GET's Response, for the few callers that read a header too. */
async function apiGetResponse(path: string): Promise<Response> {
  const res = await fetch(path, { credentials: "include" });
  if (res.status === 401) throw authLost();
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res;
}

async function apiGet<T>(path: string): Promise<T> {
  return (await apiGetResponse(path)).json() as Promise<T>;
}

/** An API failure: the friendly message, plus the server's error slug and
 *  status for callers that branch on a specific refusal (e.g. would_overflow). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly slug: string | undefined,
    readonly status: number,
    /** The error body's other fields (e.g. channel/suggested on a channel_name_clash). */
    readonly detail: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function apiSend<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "include",
    headers: {
      "X-CSRF-Token": csrfToken(),
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401) throw authLost();
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))) as {
      error?: string;
      retry_after?: number;
      detail?: string;
      message?: string;
    };
    throw new ApiError(friendlyError(detail, res.status), detail.error, res.status, detail);
  }
  return res.json() as Promise<T>;
}

/** Multipart upload with the session cookie and CSRF header attached.
 *  Not apiSend: that sets a JSON Content-Type, and multipart needs the
 *  browser to set its own boundary. Match apiSend's credentials/CSRF
 *  handling otherwise, since the CSRF guard applies to these routes too. */
async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
    body: form,
  });
  if (res.status === 401) throw authLost();
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))) as {
      error?: string;
      retry_after?: number;
      detail?: string;
    };
    throw new ApiError(friendlyError(detail, res.status), detail.error, res.status);
  }
  return res.json() as Promise<T>;
}

export function friendlyError(d: { error?: string; retry_after?: number; detail?: string; message?: string; have?: number; expected?: number; answer?: string; max?: number; item?: string }, status: number): string {
  switch (d.error) {
    case "archived":
      return "This hunt is archived (read-only).";
    case "solved":
      return "This puzzle is solved — no new voice channel.";
    case "mini":
      return "Minis share their minimeta's voice channel.";
    case "no_hunt_category":
      return "Can't find the hunt's category to copy permissions from.";
    case "matching_sheet":
      return "The matching tab belongs to this puzzle's given answers and can't be removed.";
    case "mini_no_tags":
      return "A mini can't be tagged into a group.";
    case "mini_of_a_mini":
      return "A mini can't have minis of its own.";
    case "mini_exists":
      return "This puzzle already has a mini with that name.";
    case "mini_as_target":
      return "A mini can't be a clue's target. Use the puzzle it belongs to.";
    case "mini_clue_on_parent":
      return "A mini's clue already counts as its puzzle's own, so it can't be assigned to that puzzle.";
    case "csrf":
      return "Your session expired — please refresh the page.";
    case "discord_rate_limited": {
      const secs = d.retry_after ?? 0;
      if (secs >= 3600) {
        const hrs = Math.round(secs / 3600);
        return `Discord has temporarily blocked channel changes for this bot (~${hrs}h). This is a server-side cooldown that clears on its own — retrying won't help and can extend it.`;
      }
      const mins = secs ? Math.ceil(secs / 60) : null;
      return `Discord is rate-limiting channel changes${mins ? ` — try again in ~${mins} min` : ""}.`;
    }
    case "duplicate_name":
      return "A puzzle with that name already exists.";
    case "channel_name_clash":
      return "A channel with that name already exists in this category.";
    case "round_exists":
    case "category_exists":
      return "A meta/category with that name already exists.";
    case "puzzle_name_clash":
      return "That name clashes with an existing puzzle.";
    case "guild_full":
    case "category_full":
    case "no_category_space":
      return "No channel/category space left on the Discord server.";
    case "insufficient_role":
    case "forbidden":
      return "You don't have permission for that.";
    case "hunt_archived":
      return "This hunt is archived (read-only).";
    case "sheet_create_failed":
      return "Couldn't create the Google sheet, so nothing was created — try again shortly.";
    case "parent_sheet_missing":
      return "This puzzle has no spreadsheet of its own — run Reconcile (apply) to recreate it, then try again.";
    case "sheet_mode_locked":
      return "This hunt already has puzzles or groups, so its sheet mode can't be changed.";
    case "files_mode_no_solved_sheet":
      return "A solved spreadsheet can only be turned on while the hunt's sheet mode is tabs.";
    case "bad_sheet_mode":
      return "Sheet mode must be tabs, files or groups.";
    case "sheet_mode_failed":
      return "Couldn't change the sheet mode, so nothing was changed — try again shortly.";
    case "solved_no_sheets":
      return "You can't add sheets to a solved puzzle.";
    case "sheet_not_found":
      return "That sheet no longer exists — refresh and try again.";
    case "tab_not_found":
      return "That tab isn't there any more, or it already belongs to a puzzle.";
    case "tab_being_edited":
      return "Someone is typing in that tab, so it was left where it is. Try again in a moment.";
    case "puzzle_has_no_sheet":
      return "That puzzle has no sheet of its own yet, so a tab can't be put with it.";
    case "template_not_found":
      return "That template isn't there any more. Refresh and pick from the list.";
    case "template_failed":
      return "Google Sheets refused the copy, so nothing was added. Try again shortly.";
    case "register_failed":
      return "Google Sheets refused the change, so the tab was left as it was. Try again shortly.";
    case "gsheet_unavailable":
      return "Google Sheets isn't available right now.";
    case "already_own_category":
      return "This meta already has its own Discord category.";
    case "no_template_category":
      return "Couldn't find the hunt's own Discord category to copy — check it still exists.";
    case "no_target_puzzle":
      return "Couldn't find this meta's target puzzle — refresh and try again.";
    case "not_member":
      return "That puzzle isn't in this group any more — refresh and try again.";
    case "already_target":
      return "That puzzle is already this group's target.";
    case "target_changed":
      return "This group's target changed while you were choosing — nothing was changed. Refresh and try again.";
    case "no_category_keep_only":
      return "This group has no Discord category of its own, so its puzzle can only be kept. Nothing was changed.";
    case "target_elsewhere":
      return "That puzzle is already another group's target, and a puzzle can only be the target of one group.";
    case "is_mini":
      return "That puzzle is a mini, so it can't be a group's target.";
    case "no_group_file":
      return "That group has no spreadsheet to share, so nothing was created.";
    case "bad_type":
      return "That isn't a type a group's target can be.";
    case "type_needed":
      return "This group has no target yet — choose a type.";
    case "target_missing":
      return "This group's current target can't be found — refresh and try again.";
    case "group_busy":
      return "The group kept changing while I waited — try again.";
    case "puzzle_not_found":
      return "That puzzle no longer exists — refresh and try again.";
    case "not_a_meta":
      return "Only a meta, capstone or runaround can have its own category.";
    case "bad_destination":
      return d.message || "That group has no Discord category to fold into — pick another.";
    case "same_group":
      return "Pick a different group to fold into.";
    case "destination_full":
      return "The Discord category that group is in is full, and belongs to another group. Give that group its own category first, or pick another.";
    case "would_overflow":
      return "That category would overflow and split.";
    case "guild_unavailable":
    case "bot_unavailable":
      return "The bot can't reach the Discord server right now — try again shortly.";
    case "not_linked_to_hub":
      return "This server isn't linked to a hub, so there is nowhere to copy emoji from.";
    case "no_bot_channel":
      return "This server has no #bot-commands channel to post the result in. Make one, then try again.";
    case "already_copying":
      return d.message || "Emoji are already being copied to this server; wait for that to finish.";
    case "bad_group_code":
      return "That meta no longer exists — refresh and try again.";
    case "discord_error":
      return `Discord error — please try again.`;
    case "ocr_failed":
      return "Couldn't extract text from that image — try typing the note by hand.";
    case "already_gated":
      return "This hunt already has a team role.";
    case "role_not_applied":
      return "Couldn't gate the hunt — the role couldn't be made visible (are you addable to it?).";
    case "hub_unavailable":
      return d.message || "The hub server isn't available to you.";
    case "confirm_mismatch":
      return "That doesn't match the hunt's name.";
    case "teams_still_playing":
      return d.message || "Teams are still playing — archive their servers to the hub first.";
    case "refused":
      return d.message || "That isn't possible right now.";
    case "no_minis":
      return "This puzzle has no minis.";
    case "below_minis":
      return d.message || "It can't be set below the answers its minis give.";
    case "hub_update_failed":
      return "Couldn't update the hub's channels — try again shortly.";
    case "multi_team_not_found":
      return "That multi-team hunt no longer exists — refresh and try again.";
    case "archive_running":
      return "This hunt is already being archived.";
    case "use_hub_archive":
      return "This is a team hunt — archive it to the hub instead.";
    case "hub_role_missing":
      return "The hub role for this hunt no longer exists.";
    case "not_a_member":
      return "You aren't a member of this server.";
    case "missing_role_name":
      return "Enter a team role name.";
    case "too_large":
      return d.message || "That image is too large.";
    case "google_oauth_not_configured":
      return "Google account linking is not configured on this server.";
    case "answers_short":
      return d.have != null && d.expected != null
        ? cutShortPrompt(d.have, d.expected)
        : "Fewer answers than expected so far — add the rest, or solve anyway.";
    case "bad_count":
      return d.max != null ? `The number must be between 1 and ${d.max}.` : "The number of answers must be between 1 and 50.";
    case "bad_mini":
      return "That mini is no longer part of this puzzle — refresh and try again.";
    case "bad_mode":
    case "bad_request":
      return "That request wasn't understood — refresh and try again.";
    case "not_a_mini":
      return "That is not a mini.";
    case "no_given_answers":
      return "This puzzle has no given answers.";
    case "bad_answer":
      return "Enter the answer text.";
    case "answer_too_long":
      if (d.item != null && d.max != null) return `"${d.item}" is longer than ${d.max} characters.`;
      return d.max != null
        ? `That answer is too long — an answer can be at most ${d.max} characters.`
        : "That answer is too long.";
    case "given_duplicates":
      return "Some of those are already given answers on this puzzle.";
    case "given_duplicate":
      return "That is already a given answer on this puzzle.";
    case "given_on_mini":
      return "A mini has no given answers; add them to its puzzle.";
    case "too_many_given":
      return d.max != null
        ? `That is too many given answers at once — paste at most ${d.max}.`
        : "That is too many given answers at once.";
    case "given_not_found":
      return "That given answer no longer exists — refresh and try again.";
    case "bad_given":
      return "Enter at least one given answer.";
    case "answer_not_found":
      return "That answer no longer exists — refresh and try again.";
    case "no_target":
      return "That group has no metapuzzle, so an answer can't feed it.";
    case "not_placed":
      return "That answer isn't assigned there.";
    case "mini_answer":
      return "A mini-puzzle's answers feed its minimeta.";
    case "cannot_on_meta":
      return "Metapuzzles never appear in Unassigned Feeders.";
    case "change_needs_one":
      return "This puzzle has several answers — edit or take back one of them instead.";
    case "would_reopen":
      return d.answer != null && d.have != null && d.expected != null
        ? `Taking back \`${d.answer}\` leaves ${d.have} of ${d.expected} answers, so this puzzle reopens: its channel and sheet go back to unsolved.`
        : "Taking back that answer reopens this puzzle — confirm to go ahead.";
    default:
      // A refusal the server has already put into words (the sheet moves do).
      return d.message || d.error || `${status}`;
  }
}

export class AuthError extends Error {
  constructor() {
    // The message reaches the user directly: notifyError shows err.message in a
    // toast, so the raw "auth_required" slug used to be what they saw.
    super("You have been signed out — please sign in again.");
    this.name = "AuthError";
  }
}

/** Thrown on every 401. Also drops the cached user, so App re-renders into the
 *  login screen instead of leaving a stale session on screen. */
function authLost(): AuthError {
  onAuthLost();
  return new AuthError();
}

/** Where the login button goes. Passes the current path so the server can send
 *  the user back to this page after Discord sign-in (it only honours same-site
 *  relative paths). */
export function loginUrl() {
  const here = window.location.pathname + window.location.search + window.location.hash;
  return `/api/auth/login?next=${encodeURIComponent(here)}`;
}

/** Where the "Link Google account" flow starts, returning to the current path. */
export function googleLinkUrl() {
  const here = window.location.pathname + window.location.search;
  return `/api/auth/google/link?next=${encodeURIComponent(here)}`;
}

export async function logout() {
  await fetch("/api/auth/logout", {
    method: "POST",
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
}

export function useUnlinkGoogle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend<{ ok: boolean; unlinked: boolean }>("/api/auth/google", "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }),
  });
}

/** Public instance description for the landing page; needs no session. */
export function useSiteInfo() {
  return useQuery({
    queryKey: ["site"],
    queryFn: () => apiGet<SiteInfo>("/api/auth/site"),
    retry: false,
    staleTime: Infinity,
  });
}

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const data = await apiGet<{ authenticated: boolean; user: User }>("/api/auth/me");
      return data.user;
    },
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}

/** The server's per-upload size cap, or null while unknown (loading or failed). */
export function useUploadMaxBytes(): number | null {
  const { data } = useQuery({
    queryKey: ["upload-max-bytes"],
    queryFn: async () => {
      const res = await apiGet<{ upload_max_bytes?: number }>("/api/auth/me");
      return res.upload_max_bytes ?? null;
    },
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
  return data ?? null;
}

export function useRootLoad(view: string, id: string | null, range: string) {
  const q = new URLSearchParams({ view, range });
  if (id) q.set("id", id);
  return useQuery({
    queryKey: ["root-load", view, id, range],
    queryFn: () => apiGet<{ panels: LoadPanel[] }>(`/api/root/load?${q}`),
    // Keep the old charts on screen while another range/view loads.
    placeholderData: keepPreviousData,
    retry: false,
    refetchInterval: 60_000,
  });
}

export function useRootServers(range: string) {
  return useQuery({
    queryKey: ["root-servers", range],
    queryFn: () => apiGet<{ servers: LoadServer[] }>(`/api/root/servers?range=${range}`),
    retry: false,
    refetchInterval: 60_000,
  });
}

export function useHunts() {
  return useQuery({
    queryKey: ["hunts"],
    queryFn: () => apiGet<HuntList>("/api/hunts"),
  });
}

/** Fetch a hunt's board for the cache. THE one place the rule "while this tab
 *  has a given-answer write in flight for a hunt, nothing replaces that hunt's
 *  board on screen" is enforced: a response that arrives during such a write is
 *  dropped and the board in hand kept, whatever asked for it (the 30 s poll, a
 *  board push, another action's refetch). The server's copy lacks the later
 *  taps, and the last write to settle refetches (`flightSettled`). */
export async function fetchHuntBoard(qc: QueryClient, uid: string): Promise<HuntDetail> {
  const fresh = await apiGet<HuntDetail>(`/api/hunts/${uid}`);
  if (givenWritesInFlight(uid)) {
    const held = qc.getQueryData<HuntDetail>(["hunt", uid]);
    if (held) return held;
  }
  return fresh;
}

export function useHunt(uid: string | undefined) {
  return useQuery({
    queryKey: ["hunt", uid],
    queryFn: ({ client }) => fetchHuntBoard(client, uid as string),
    enabled: !!uid,
    refetchInterval: 30_000,
  });
}

export function useAddNote(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, note }: { puzzleId: number; note: string }) =>
      apiSend<{ notes: string[] }>(`/api/puzzles/${puzzleId}/notes`, "POST", { note }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useEraseNote(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, index }: { puzzleId: number; index: number }) =>
      apiSend<{ notes: string[] }>(`/api/puzzles/${puzzleId}/notes/${index}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useAddSheet(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, name }: { puzzleId: number; name: string }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/sheets`, "POST", { name }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** A ready-made sheet for a type of puzzle: a tab of the site's template workbook. */
export type SheetTemplate = { id: string; name: string };

/** The templates on offer, the same for every hunt. The bot remembers them for five minutes too. */
export function useSheetTemplates() {
  return useQuery({
    queryKey: ["sheet-templates"],
    queryFn: () => apiGet<{ templates: SheetTemplate[] }>("/api/sheet-templates").then((r) => r.templates),
    staleTime: 5 * 60_000,
  });
}

export function useAddTemplate(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, template }: { puzzleId: number; template: string }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/sheets`, "POST", { template }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

type ListedSheets = { sheets?: { id: number }[]; mini_puzzles?: ListedSheets[] };
type SheetsOnBoard = { board?: { puzzles: ListedSheets[] }[]; hunt_sheets?: { id: number }[] };

/** The hunt payload without one sheet, wherever it is listed: a puzzle (which can be in several
 *  groups), a mini, or the hunt's own working sheets. */
export function withoutSheet<D extends SheetsOnBoard>(detail: D, sheetId: number): D {
  const keep = (s: { id: number }) => s.id !== sheetId;
  const strip = (p: ListedSheets): ListedSheets => ({
    ...p,
    ...(p.sheets && { sheets: p.sheets.filter(keep) }),
    ...(p.mini_puzzles && { mini_puzzles: p.mini_puzzles.map(strip) }),
  });
  return {
    ...detail,
    ...(detail.board && { board: detail.board.map((g) => ({ ...g, puzzles: g.puzzles.map(strip) })) }),
    ...(detail.hunt_sheets && { hunt_sheets: detail.hunt_sheets.filter(keep) }),
  };
}

/** Take a sheet away: unlink it (off the list, its tab stays) or delete its tab. `puzzleId` null
 *  is one of the hunt's working sheets. It leaves the list at once; a refusal brings it back. */
export function useTakeSheet(uid: string) {
  const qc = useQueryClient();
  const mutationKey = ["takeSheet", uid];
  return useMutation({
    mutationKey,
    mutationFn: ({ puzzleId, sheetId, unlink }: { puzzleId: number | null; sheetId: number; unlink: boolean }) => {
      const path = `/api/${puzzleId === null ? `hunts/${uid}` : `puzzles/${puzzleId}`}/sheets/${sheetId}`;
      return unlink ? apiSend<{ ok: boolean }>(`${path}/unlink`, "POST") : apiSend<{ ok: boolean }>(path, "DELETE");
    },
    onMutate: async ({ sheetId }) => {
      await qc.cancelQueries({ queryKey: ["hunt", uid] });
      qc.setQueryData<SheetsOnBoard | undefined>(["hunt", uid], (old) => old && withoutSheet(old, sheetId));
    },
    // Here, not in the mutate() call: that one is dropped if the drawer closes first.
    onError: notifyError,
    // Refetch once the last one is done, so an earlier reply cannot bring a later one back.
    onSettled: () => {
      if (qc.isMutating({ mutationKey }) <= 1) return qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

/** A working sheet belonging to the hunt rather than to a puzzle — the web
 *  equivalent of `!add_sheet` run in a hunt channel. */
export function useAddHuntSheet(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ name }: { name: string }) =>
      apiSend<{ ok: boolean }>(`/api/hunts/${uid}/sheets`, "POST", { name }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** A tab someone added by hand that belongs to nothing yet. */
export interface UnregisteredTab {
  spreadsheet_id: string;
  page_id: string;
  title: string;
  /** Which spreadsheet it is in, in words. */
  place: string;
  url: string | null;
  /** The puzzle its title names, if it clearly names one. */
  puzzle_id: number | null;
}

/** On a click only: it reads every spreadsheet the hunt shares between puzzles. */
export function useFindUnregisteredTabs(uid: string) {
  return useMutation({
    mutationFn: () =>
      apiGet<{ tabs: UnregisteredTab[]; unread: string[] }>(`/api/hunts/${uid}/unregistered-tabs`),
  });
}

/** Register one tab to a puzzle, or to the hunt (`puzzleId` null). */
export function useRegisterTab(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tab, puzzleId }: { tab: UnregisteredTab; puzzleId: number | null }) =>
      apiSend<{ ok: boolean; moved: boolean; original_left: boolean }>(
        `/api/hunts/${uid}/unregistered-tabs`, "POST",
        { spreadsheet_id: tab.spreadsheet_id, page_id: tab.page_id, puzzle_id: puzzleId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useUploadMedia(huntUid: string) {
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      // width/height/tile_status come back too (B1): a caller creating a
      // canvas needs them to know whether to wait for tiling.
      return apiUpload<{
        id: number; url: string; width: number; height: number;
        tile_status: "none" | "pending" | "ready" | "failed";
      }>(`/api/hunts/${huntUid}/media`, form);
    },
  });
}

export function useAddEvidence(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, sheetId, note, mediaId }:
      { puzzleId: number | null; sheetId: number | null; note: string; mediaId: number | null }) =>
      apiSend<{ id: number; note: string }[]>("/api/evidence", "POST", {
        hunt_uid: huntUid,
        source_puzzle_id: puzzleId,
        source_sheet_id: sheetId,
        notes: note ? [note] : [],
        media_id: mediaId,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", huntUid] });
      qc.invalidateQueries({ queryKey: ["evidence", huntUid] });
    },
  });
}

export function useSetPuzzleLink(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, url }: { puzzleId: number; url: string }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/link`, "POST", { url }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** A group's own page on the hunt site. *expected* is the link on screen: the server refuses
 *  if it has changed since. *clearIds* are the groups a confirmed move takes the page from.
 *  An empty *url* removes the link. */
export function useSetGroupLink(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ groupId, url, expected, clearIds }:
      { groupId: number; url: string; expected: string; clearIds?: number[] }) =>
      apiSend<{ ok: boolean }>(`/api/groups/${groupId}/link`, "POST", url === ""
        ? { unlink: true, expected_url: expected }
        : { url, expected_url: expected, ...(clearIds ? { clear_group_ids: clearIds, confirm_move: true } : {}) }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useConvertToMeta(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; warning?: string }>(
        `/api/puzzles/${puzzleId}/convert-to-meta`, "POST",
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useRenamePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, name, acceptChannelSuffix }:
                 { puzzleId: number; name: string; acceptChannelSuffix?: boolean }) =>
      apiSend<{ ok: boolean; warning?: string }>(
        `/api/puzzles/${puzzleId}/rename`, "POST",
        acceptChannelSuffix ? { name, accept_channel_suffix: true } : { name },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useRenameGroup(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tagGroupId, name }: { tagGroupId: number; name: string }) =>
      apiSend<{ ok: boolean }>(
        `/api/tag_groups/${tagGroupId}/rename`, "POST", { name },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useChangeGroupType(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    // onTarget: what happens to the group's target when it becomes a plain Group.
    // expectedTargetId goes with "delete": the puzzle the dialog named, so the server
    // refuses when the target has since changed.
    // keptPuzzleId / newTarget: a plain group's choice of target (neither: the server's).
    mutationFn: ({ tagGroupId, type, onTarget, expectedTargetId, keptPuzzleId, newTarget }: {
      tagGroupId: number; type: string; onTarget?: OnTarget; expectedTargetId?: number;
      keptPuzzleId?: number; newTarget?: boolean;
    }) =>
      // deleted: present only when a delete was tried; whether the puzzle went.
      apiSend<ChangeTypeResult & { ok: boolean; summary?: string; warning?: string }>(
        `/api/tag_groups/${tagGroupId}/change-type`, "POST",
        { type, on_target: onTarget, expected_target_id: expectedTargetId,
          kept_puzzle_id: keptPuzzleId, new_target: newTarget },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
    // The target, or the chosen puzzle, changed while the dialog was open: re-read the board.
    onError: (err) => {
      if (err instanceof ApiError && (err.slug === "target_changed" || err.slug === "choice_changed")) {
        void qc.invalidateQueries({ queryKey: ["hunt", uid] });
      }
    },
  });
}

/** What may happen to a group's target when the group becomes a plain Group. */
export function useChangeTypePreview(tagGroupId: number) {
  return useQuery({
    queryKey: ["change-type-preview", tagGroupId],
    queryFn: () => apiGet<ChangeTypePreview>(`/api/tag_groups/${tagGroupId}/change-type/preview`),
    // Always read on open: the target, and whether people have posted, can change.
    staleTime: 0,
    gcTime: 0,
    // The dialog is open and waiting: say it failed after one more try, not three.
    retry: 1,
  });
}

export function useMakeGroupTarget(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    // expectedTargetId: the group's target as the modal showed it (null: none),
    // so the server refuses a choice made against a target that has since changed.
    mutationFn: ({ tagGroupId, puzzleId, type, oldTarget, expectedTargetId }: {
      tagGroupId: number; puzzleId: number; type: string | null; oldTarget: "keep" | "remove" | "delete";
      expectedTargetId: number | null;
    }) =>
      // deleted/delete_note: present only when old_target "delete" ran.
      apiSend<{ ok: boolean; summary?: string; warning?: string; deleted?: boolean;
                delete_note?: string }>(
        `/api/tag_groups/${tagGroupId}/make-target`, "POST",
        { puzzle_id: puzzleId, old_target: oldTarget, expected_target_id: expectedTargetId,
          ...(type ? { type } : {}) },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
    // The target moved while the dialog was open: re-read the board so the
    // reopened dialog shows the current target.
    onError: (err) => {
      if (err instanceof ApiError && err.slug === "target_changed") {
        void qc.invalidateQueries({ queryKey: ["hunt", uid] });
      }
    },
  });
}

export interface ExtractCategoryPreview {
  own_category: boolean;
  free_category_slots: number;
  moving: { id: number; name: string }[];
  staying: { id: number; name: string }[];
}

export function useExtractCategoryPreview(tagGroupId: number | null, enabled: boolean) {
  return useQuery({
    queryKey: ["extract-category-preview", tagGroupId],
    queryFn: () =>
      apiGet<ExtractCategoryPreview>(`/api/tag_groups/${tagGroupId}/extract-category/preview`),
    enabled: enabled && tagGroupId != null,
    // Slot count and membership change under us; always re-read on open.
    staleTime: 0,
    gcTime: 0,
  });
}

export function useExtractCategory(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tagGroupId, ownFile = false }: { tagGroupId: number; ownFile?: boolean }) =>
      apiSend<{
        ok: boolean;
        category_name: string;
        /** Present only when a file of its own was asked for too. */
        own_file?: { ok: boolean; url?: string | null; error?: string; message?: string };
        warning?: string;
      }>(
        `/api/tag_groups/${tagGroupId}/extract-category`, "POST", ownFile ? { own_file: true } : undefined,
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useConsolidateCategory(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      tagGroupId,
      destinationTagGroupId,
      force,
      movePlacedSheets = false,
    }: {
      tagGroupId: number;
      destinationTagGroupId: number;
      force: boolean;
      /** Also move tabs that are already in another group's file (their links change). */
      movePlacedSheets?: boolean;
    }) =>
      apiSend<{ ok: boolean; destination_name: string; sheets: number; warning?: string }>(
        `/api/tag_groups/${tagGroupId}/consolidate`, "POST",
        { destination_tag_group_id: destinationTagGroupId, force, move_placed_sheets: movePlacedSheets },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

// --- The deliberate sheet moves (sheet engine stage 4) -----------------------

/** Move a puzzle's sheet into a group's file. Its link changes. */
export function useMoveSheet(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, tagGroupId }: { puzzleId: number; tagGroupId: number }) =>
      apiSend<{ ok: boolean; url: string | null; group: string | null; file_made: boolean }>(
        `/api/puzzles/${puzzleId}/sheet/move`, "POST", { tag_group_id: tagGroupId },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Give a puzzle a file of its own again. Its link changes. */
export function useOwnFile(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; url: string | null }>(`/api/puzzles/${puzzleId}/sheet/own`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Collect a group's sheets into its file. The server replies at once and does
 *  the work in the background: the board follows each sheet as it lands. */
export function useCollectSheets(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (tagGroupId: number) =>
      apiSend<{ ok: boolean; started: boolean; sheets: number; group: string }>(
        `/api/tag_groups/${tagGroupId}/collect-sheets`, "POST",
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Modes for solve-variant actions (mirrors web/actions.py). */
export type SolveMode = "full" | "partial" | "change" | "add";

export interface PuzzlePatch {
  status?: string;
  priority?: string;
  puzzle_type?: string;
}

export function useUpdatePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, patch }: { puzzleId: number; patch: PuzzlePatch }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}`, "PATCH", patch),
    onMutate: ({ puzzleId, patch }) =>
      patch.priority ? showPriority(qc, uid, { puzzleId }, patch.priority) : undefined,
    onError: (_e, _v, ctx) => {
      if (ctx?.previous) qc.setQueryData(["hunt", uid], ctx.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Show a picked priority now; returns the board to go back to if it is refused. */
async function showPriority(
  qc: QueryClient, uid: string, on: { puzzleId: number } | { groupId: number }, priority: string,
) {
  await qc.cancelQueries({ queryKey: ["hunt", uid] });
  const previous = qc.getQueryData<HuntDetail>(["hunt", uid]);
  if (previous?.board) {
    qc.setQueryData(["hunt", uid], { ...previous, board: withPriorityApplied(previous.board, on, priority) });
  }
  return { previous };
}

/** A group's priority: its target's, or a plain group's own. */
export function useSetGroupPriority(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ groupId, priority }: { groupId: number; priority: string }) =>
      apiSend<{ ok: boolean }>(`/api/tag_groups/${groupId}/priority`, "POST", { priority }),
    onMutate: ({ groupId, priority }) => showPriority(qc, uid, { groupId }, priority),
    onError: (_e, _v, ctx) => {
      if (ctx?.previous) qc.setQueryData(["hunt", uid], ctx.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

type SolvablePuzzle = { id: number; solved?: boolean; solution?: string | null; status?: string | null;
  mini_puzzles?: SolvablePuzzle[] } & Record<string, unknown>;
type SolvableGroup = { tag_group_id: number; puzzles: SolvablePuzzle[] } & Record<string, unknown>;

/** The board with a solve of *puzzleId* shown at once, before the server answers:
 *  the puzzle itself, or a child nested under a puzzle's `mini_puzzles`. */
export function withSolveApplied<G extends SolvableGroup>(
  board: G[], puzzleId: number, solution: string, mode?: SolveMode, backsolved = false,
): G[] {
  const apply = (p: SolvablePuzzle): SolvablePuzzle => {
    const hit = p.id === puzzleId
      ? { ...p, solved: mode === "full" || p.solved, solution, status: mode === "full" ? (backsolved ? "backsolved" : "solved") : p.status }
      : p;
    return p.mini_puzzles?.some((m) => m.id === puzzleId)
      ? { ...hit, mini_puzzles: p.mini_puzzles.map(apply) }
      : hit;
  };
  return board.map((g) => ({ ...g, puzzles: g.puzzles.map(apply) }));
}

export function useSolvePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, solution, mode, allowShort, backsolved }: { puzzleId: number; solution: string; mode?: SolveMode; allowShort?: boolean; backsolved?: boolean }) =>
      apiSend<{ ok: boolean; solution: string; solved: boolean; line?: string; warning?: string }>(
        `/api/puzzles/${puzzleId}/solve`,
        "POST",
        {
          solution, mode: mode ?? "full", ...(allowShort ? { allow_short: true } : {}),
          ...(backsolved ? { backsolved: true } : {}),
        }
      ),
    onMutate: async ({ puzzleId, solution, mode, backsolved }) => {
      await qc.cancelQueries({ queryKey: ["hunt", uid] });
      const previous = qc.getQueryData(["hunt", uid]) as { board?: SolvableGroup[] } | undefined;
      if (previous?.board) {
        qc.setQueryData(["hunt", uid], {
          ...previous,
          board: withSolveApplied(previous.board, puzzleId, solution, mode, backsolved),
        });
      }
      return { previous };
    },
    onError: (_e, _v, ctx) => {
      if (ctx?.previous) qc.setQueryData(["hunt", uid], ctx.previous);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Set the expected answer count; `guess` leaves it marked unconfirmed. */
export function useSetExpectedAnswers(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, count, guess }: { puzzleId: number; count: number; guess: boolean }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/answers/expected`, "POST", { count, guess }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useEditAnswer(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, answerId, answer }: { puzzleId: number; answerId: number; answer: string }) =>
      apiSend<{ ok: boolean; solved?: boolean }>(`/api/puzzles/${puzzleId}/answers/${answerId}`, "PATCH", { answer }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Take back one answer. On a solved puzzle this reopens it. */
export function useRemoveAnswer(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, answerId, confirmReopen }: { puzzleId: number; answerId: number; confirmReopen?: boolean }) =>
      apiSend<{ ok: boolean; solved?: boolean }>(
        `/api/puzzles/${puzzleId}/answers/${answerId}`,
        "DELETE",
        confirmReopen ? { confirm_reopen: true } : undefined,
      ),
    onSettled: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

type GivenPuzzle = { id: number; given_answers?: GivenAnswer[]; mini_puzzles?: GivenPuzzle[] } & Record<string, unknown>;
type GivenGroup = { puzzles: GivenPuzzle[] } & Record<string, unknown>;

/** The board with *puzzleId*'s given answers replaced (a puzzle can sit in
 *  several groups, so every copy is). A mini carries no such key and is left alone. */
export function withGivenSet<G extends GivenGroup>(board: G[], puzzleId: number, given: GivenAnswer[]): G[] {
  return board.map((g) => ({
    ...g,
    puzzles: g.puzzles.map((p) => (p.id === puzzleId ? { ...p, given_answers: given } : p)),
  }));
}

function givenOf(qc: QueryClient, uid: string, puzzleId: number): GivenAnswer[] {
  const detail = qc.getQueryData<{ board?: GivenGroup[] }>(["hunt", uid]);
  for (const g of detail?.board ?? []) {
    const hit = g.puzzles.find((p) => p.id === puzzleId);
    if (hit) return hit.given_answers ?? [];
  }
  return [];
}

function setGiven(qc: QueryClient, uid: string, puzzleId: number, given: GivenAnswer[]) {
  qc.setQueryData<{ board?: GivenGroup[] } | undefined>(["hunt", uid], (old) =>
    old?.board ? { ...old, board: withGivenSet(old.board, puzzleId, given) } : old);
}

/** Does a failed given-answers action get an error toast? Not when the section
 *  re-asks the question instead (a repeat it asks about); everything else does. */
export function givenErrorToasts(e: unknown): boolean {
  return !(e instanceof ApiError && (e.slug === "given_duplicates" || e.slug === "given_duplicate"));
}

// Given mutations in flight per (hunt, puzzle). With several at once, a response
// that does not yet include the later ones must not overwrite their optimistic
// state, and a failure must not restore a snapshot that predates them.
const givenInFlight = new Map<string, number>();
// A placement counts under its puzzle's id. A mini's expected count counts under
// its own key (`expectedFlight`): it holds off board refetches like the rest, but
// must not stop a lone placement on that puzzle applying its reply or rolling back.
type FlightId = number | string;
const expectedFlight = (parentId: number): FlightId => `expected-${parentId}`;
const flightKey = (uid: string, puzzleId: FlightId) => `${uid}:${puzzleId}`;
const flightCount = (uid: string, puzzleId: FlightId) => givenInFlight.get(flightKey(uid, puzzleId)) ?? 0;
function flightStart(uid: string, puzzleId: FlightId) { givenInFlight.set(flightKey(uid, puzzleId), flightCount(uid, puzzleId) + 1); }
function flightEnd(uid: string, puzzleId: FlightId) {
  const n = flightCount(uid, puzzleId) - 1;
  if (n > 0) givenInFlight.set(flightKey(uid, puzzleId), n); else givenInFlight.delete(flightKey(uid, puzzleId));
}
/** Is a given write (add, edit, remove, a placement, feeds-nothing, a mini's
 *  expected count) still in flight for this hunt, in this tab? While one is, the board must not
 *  be refetched: the server's copy lacks the later writes, and would take their
 *  shown state off the screen until their own replies land. The last to settle
 *  refetches (`flightSettled`), so a change skipped meanwhile is shown then. */
export function givenWritesInFlight(uid: string): boolean {
  for (const key of givenInFlight.keys()) if (key.startsWith(`${uid}:`)) return true;
  return false;
}
function flightSettled(qc: QueryClient, uid: string, puzzleId: FlightId) {
  flightEnd(uid, puzzleId);
  if (!givenWritesInFlight(uid)) return qc.invalidateQueries({ queryKey: ["hunt", uid] });
}

/** What a given-answer action does to the cached list at once, the same shape
 *  the three hooks below share: show it, put it back on failure, settle on the
 *  server's list, then refetch. */
function givenOptions<V extends { puzzleId: number }, R extends { given_answers: GivenAnswer[] }>(
  qc: QueryClient, uid: string, send: (v: V) => Promise<R>, show: (list: GivenAnswer[], v: V) => GivenAnswer[],
) {
  return {
    mutationFn: send,
    onMutate: async (v: V) => {
      flightStart(uid, v.puzzleId);
      await qc.cancelQueries({ queryKey: ["hunt", uid] });
      const previous = givenOf(qc, uid, v.puzzleId);
      setGiven(qc, uid, v.puzzleId, show(previous, v));
      return { previous };
    },
    // Counted with the placements on the same puzzle (see `placementOptions`):
    // a reply or a rollback is applied only when it is the last in flight.
    onSuccess: (data: R, v: V) => {
      if (flightCount(uid, v.puzzleId) <= 1) setGiven(qc, uid, v.puzzleId, data.given_answers);
    },
    // Here, not in each mutate() call: a call's callbacks are dropped when the
    // component unmounts first (drawer closed), which would roll back silently.
    onError: (e: unknown, v: V, ctx: { previous: GivenAnswer[] } | undefined) => {
      if (ctx && flightCount(uid, v.puzzleId) <= 1) setGiven(qc, uid, v.puzzleId, ctx.previous);
      if (givenErrorToasts(e)) notifyError(e);
    },
    onSettled: (_d: unknown, _e: unknown, v: V) => flightSettled(qc, uid, v.puzzleId),
  };
}

export type GivenDuplicates = "ask" | "all" | "skip";

/** `shown` is what to show before the server answers (the paste after the
 *  duplicates rule the person chose); the server repeats the rule itself. */
export interface AddGivenVars { puzzleId: number; text: string; duplicates: GivenDuplicates; shown: string[] }

let tempGivenId = 0;

export function addGivenOptions(qc: QueryClient, uid: string) {
  return givenOptions(
    qc, uid,
    (v: AddGivenVars) => apiSend<{ added: number; given_answers: GivenAnswer[] }>(
      `/api/puzzles/${v.puzzleId}/given`, "POST", { text: v.text, duplicates: v.duplicates }),
    (list, v) => {
      let next = Math.max(0, ...list.map((g) => g.position));
      // Negative ids: not the server's, never matched against a real row, and
      // never reused, so two adds in flight do not share React keys.
      return [...list, ...v.shown.map((answer) => ({ id: --tempGivenId, answer, position: ++next, feeds_nothing: false, placed_on: [] }))];
    },
  );
}
export const useAddGiven = (uid: string) => { const qc = useQueryClient(); return useMutation(addGivenOptions(qc, uid)); };

export interface EditGivenVars { puzzleId: number; answerId: number; answer: string; confirmDuplicate?: boolean }

export function editGivenOptions(qc: QueryClient, uid: string) {
  return givenOptions(
    qc, uid,
    (v: EditGivenVars) => apiSend<{ given_answers: GivenAnswer[] }>(
      `/api/puzzles/${v.puzzleId}/given/${v.answerId}`, "PATCH",
      { answer: v.answer, confirm_duplicate: v.confirmDuplicate ?? false }),
    (list, v) => list.map((g) => (g.id === v.answerId ? { ...g, answer: v.answer.trim().toUpperCase() } : g)),
  );
}
export const useEditGiven = (uid: string) => { const qc = useQueryClient(); return useMutation(editGivenOptions(qc, uid)); };

export interface RemoveGivenVars { puzzleId: number; answerId: number }

export function removeGivenOptions(qc: QueryClient, uid: string) {
  return givenOptions(
    qc, uid,
    (v: RemoveGivenVars) => apiSend<{ given_answers: GivenAnswer[] }>(
      `/api/puzzles/${v.puzzleId}/given/${v.answerId}`, "DELETE"),
    (list, v) => list.filter((g) => g.id !== v.answerId),
  );
}
export const useRemoveGiven = (uid: string) => { const qc = useQueryClient(); return useMutation(removeGivenOptions(qc, uid)); };

export interface MiniGivenState { id: number; given_expected: number | null; given_expected_confirmed: boolean }

/** `withGivenSet` plus, when *minis* is given, the expected count and its
 *  confirmed flag on each of the puzzle's minis the list names. Every copy of
 *  the puzzle is updated; nothing else is touched. */
export function withGivenState<G extends GivenGroup>(
  board: G[], puzzleId: number, given: GivenAnswer[], minis?: MiniGivenState[],
): G[] {
  return board.map((g) => ({
    ...g,
    puzzles: g.puzzles.map((p) => {
      if (p.id !== puzzleId) return p;
      const next: GivenPuzzle = { ...p, given_answers: given };
      if (minis && p.mini_puzzles) {
        next.mini_puzzles = p.mini_puzzles.map((m) => {
          const hit = minis.find((x) => x.id === m.id);
          return hit ? { ...m, given_expected: hit.given_expected, given_expected_confirmed: hit.given_expected_confirmed } : m;
        });
      }
      return next;
    }),
  }));
}

function setGivenState(qc: QueryClient, uid: string, puzzleId: number, given: GivenAnswer[], minis?: MiniGivenState[]) {
  qc.setQueryData<{ board?: GivenGroup[] } | undefined>(["hunt", uid], (old) =>
    old?.board ? { ...old, board: withGivenState(old.board, puzzleId, given, minis) } : old);
}

export interface GivenStateReply { given_answers: GivenAnswer[]; minis: MiniGivenState[] }

/** Like `givenOptions` for the placement hooks: the caller supplies the list to
 *  show (`shown`), the response also carries the minis' expected counts, and
 *  overlapping requests on one puzzle do not overwrite each other. */
function placementOptions<V extends { puzzleId: number; shown: GivenAnswer[] }>(
  qc: QueryClient, uid: string, send: (v: V) => Promise<GivenStateReply>,
) {
  return {
    mutationFn: send,
    onMutate: async (v: V) => {
      flightStart(uid, v.puzzleId);
      await qc.cancelQueries({ queryKey: ["hunt", uid] });
      const previous = givenOf(qc, uid, v.puzzleId);
      setGiven(qc, uid, v.puzzleId, v.shown);
      return { previous };
    },
    onSuccess: (data: GivenStateReply, v: V) => {
      if (flightCount(uid, v.puzzleId) <= 1) setGivenState(qc, uid, v.puzzleId, data.given_answers, data.minis);
    },
    onError: (e: unknown, v: V, ctx: { previous: GivenAnswer[] } | undefined) => {
      if (ctx && flightCount(uid, v.puzzleId) <= 1) setGiven(qc, uid, v.puzzleId, ctx.previous);
      if (givenErrorToasts(e)) notifyError(e);
    },
    // Refetch once the last one is done, so a refetch cannot land between two.
    onSettled: (_d: unknown, _e: unknown, v: V) => flightSettled(qc, uid, v.puzzleId),
  };
}

export interface PlaceGivenVars { puzzleId: number; op: Extract<GivenOp, { kind: "place" | "remove" | "clear" }>; shown: GivenAnswer[] }

export function placeGivenOptions(qc: QueryClient, uid: string) {
  return placementOptions(qc, uid, (v: PlaceGivenVars) => {
    const body = v.op.kind === "clear" ? { mode: "clear" }
      : { mini_id: v.op.miniId, mode: v.op.kind === "remove" ? "remove" : v.op.mode };
    return apiSend<GivenStateReply>(`/api/puzzles/${v.puzzleId}/given/${v.op.answerId}/placement`, "POST", body);
  });
}
export const usePlaceGiven = (uid: string) => { const qc = useQueryClient(); return useMutation(placeGivenOptions(qc, uid)); };

export interface GivenFeedsNothingVars { puzzleId: number; answerId: number; on: boolean; shown: GivenAnswer[] }

export function givenFeedsNothingOptions(qc: QueryClient, uid: string) {
  return placementOptions(qc, uid, (v: GivenFeedsNothingVars) =>
    apiSend<GivenStateReply>(`/api/puzzles/${v.puzzleId}/given/${v.answerId}/feeds_nothing`, "POST", { on: v.on }));
}
export const useGivenFeedsNothing = (uid: string) => { const qc = useQueryClient(); return useMutation(givenFeedsNothingOptions(qc, uid)); };

export interface SetGivenExpectedVars { parentId: number; miniId: number; count: number | null; guess: boolean }
interface ExpectedPair { given_expected: number | null; given_expected_confirmed: boolean }

function miniPair(qc: QueryClient, uid: string, parentId: number, miniId: number): ExpectedPair | undefined {
  const detail = qc.getQueryData<{ board?: GivenGroup[] }>(["hunt", uid]);
  for (const g of detail?.board ?? []) {
    const m = g.puzzles.find((p) => p.id === parentId)?.mini_puzzles?.find((x) => x.id === miniId);
    if (m) return { given_expected: (m.given_expected as number | null | undefined) ?? null, given_expected_confirmed: (m.given_expected_confirmed as boolean | undefined) ?? true };
  }
  return undefined;
}

function setMiniPair(qc: QueryClient, uid: string, parentId: number, miniId: number, pair: ExpectedPair) {
  qc.setQueryData<{ board?: GivenGroup[] } | undefined>(["hunt", uid], (old) => old?.board ? {
    ...old,
    board: old.board.map((g) => ({
      ...g,
      puzzles: g.puzzles.map((p) => p.id !== parentId || !p.mini_puzzles ? p : {
        ...p,
        mini_puzzles: p.mini_puzzles.map((m) => (m.id === miniId ? { ...m, ...pair } : m)),
      }),
    })),
  } : old);
}

export function setGivenExpectedOptions(qc: QueryClient, uid: string) {
  return {
    mutationFn: (v: SetGivenExpectedVars) =>
      apiSend<ExpectedPair>(`/api/puzzles/${v.miniId}/given_expected`, "POST", { count: v.count, guess: v.guess }),
    onMutate: async (v: SetGivenExpectedVars) => {
      flightStart(uid, expectedFlight(v.parentId));
      await qc.cancelQueries({ queryKey: ["hunt", uid] });
      const previous = miniPair(qc, uid, v.parentId, v.miniId);
      setMiniPair(qc, uid, v.parentId, v.miniId, { given_expected: v.count, given_expected_confirmed: v.count === null ? true : !v.guess });
      return { previous };
    },
    onSuccess: (data: ExpectedPair, v: SetGivenExpectedVars) =>
      setMiniPair(qc, uid, v.parentId, v.miniId, { given_expected: data.given_expected, given_expected_confirmed: data.given_expected_confirmed }),
    onError: (e: unknown, v: SetGivenExpectedVars, ctx: { previous: ExpectedPair | undefined } | undefined) => {
      if (ctx?.previous) setMiniPair(qc, uid, v.parentId, v.miniId, ctx.previous);
      notifyError(e);
    },
    onSettled: (_d: unknown, _e: unknown, v: SetGivenExpectedVars) => flightSettled(qc, uid, expectedFlight(v.parentId)),
  };
}
export const useSetGivenExpected = (uid: string) => { const qc = useQueryClient(); return useMutation(setGivenExpectedOptions(qc, uid)); };

export const REBUILD_FAILED = "The matching tab could not be rebuilt. Try again.";

export const rebuildGivenMatchingKey = (uid: string) => ["given-matching-rebuild", uid];

export function rebuildGivenMatchingOptions(qc: QueryClient, uid: string) {
  return {
    mutationKey: rebuildGivenMatchingKey(uid),
    mutationFn: async ({ puzzleId }: { puzzleId: number }) => {
      const r = await apiSend<{ ok: boolean; problems?: string[]; error?: string }>(
        `/api/puzzles/${puzzleId}/given_matching/rebuild`, "POST");
      if (!r.ok) throw new Error(REBUILD_FAILED);
      return { ok: true as const, problems: r.problems ?? [] };
    },
    // A rebuilt or remade tab can change the puzzle's sheets list.
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  };
}
export const useRebuildGivenMatching = (uid: string) => { const qc = useQueryClient(); return useMutation(rebuildGivenMatchingOptions(qc, uid)); };

export function useUnsolvePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId }: { puzzleId: number }) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/unsolve`, "POST"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

export function useCreateMini(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ puzzleId, name }: { puzzleId: number; name: string }) =>
      apiSend<{ ok: boolean; mini_id: number; name: string; channel_id: string }>(
        `/api/puzzles/${puzzleId}/minis`,
        "POST",
        { name }
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

export function useDeleteMini(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    // Nested under the parent: the server checks the mini really is its child.
    mutationFn: ({ parentId, miniId }: { parentId: number; miniId: number }) =>
      apiSend<{ ok: boolean; warning?: string }>(
        `/api/puzzles/${parentId}/minis/${miniId}`,
        "DELETE"
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

export function useDeleteMinis(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; deleted: number; warning?: string }>(
        `/api/puzzles/${puzzleId}/minis`,
        "DELETE"
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

export function useCreatePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ name, metaCode, acceptChannelSuffix }:
                 { name: string; metaCode: string; acceptChannelSuffix?: boolean }) =>
      apiSend<{ ok: boolean; puzzle_id: number }>(`/api/hunts/${uid}/puzzles`, "POST", {
        name,
        group_code: metaCode,
        ...(acceptChannelSuffix ? { accept_channel_suffix: true } : {}),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/**
 * Meta/round types accepted by create_meta. The dropdown's runtime list comes
 * from the hunt-detail API (CREATE_META_TYPES in puzzle_service.py); this union
 * is a compile-time guard on the create-meta payload. Keep them in sync.
 */
export type MetaType = "Metapuzzle" | "Group" | "Capstone" | "Runaround" | "Round";

export function useCreateMeta(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ name, type, sheetTagGroupId }: {
      name: string;
      type?: MetaType;
      /** The group whose spreadsheet the new target's sheet goes into; absent: its own. */
      sheetTagGroupId?: number | null;
    }) =>
      apiSend<{ ok: boolean; group_code: string }>(`/api/hunts/${uid}/metas`, "POST", {
        name,
        ...(type ? { type } : {}),
        ...(sheetTagGroupId != null ? { sheet_tag_group_id: sheetTagGroupId } : {}),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export type RetagMode = "move" | "add" | "remove" | "clear";
// User-selectable edge types. 'target' is system-owned but allowed when clearing a
// target's deliberate self-feed; the backend guards it to the group's own target.
export type EdgeType = "feeds" | "informs" | "none" | "target";

export function retagRequest({ puzzleId, metaCode, mode, edge }: {
  puzzleId: number;
  metaCode: string;
  mode: RetagMode;
  edge?: EdgeType;
}) {
  return apiSend<{ ok: boolean; warning?: string }>(`/api/puzzles/${puzzleId}/meta`, "POST", {
    group_code: metaCode,
    mode,
    ...(edge ? { edge } : {}),
  });
}

export function useRetagPuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: retagRequest,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export type PlaceMode = "add" | "only" | "remove";

export function placeAnswerRequest({ puzzleId, answerId, groupCode, mode }: {
  puzzleId: number;
  answerId: number;
  groupCode?: string;
  mode: PlaceMode | "clear";
}) {
  return apiSend<{ ok: boolean; warning?: string }>(
    `/api/puzzles/${puzzleId}/answers/${answerId}/placement`,
    "POST",
    mode === "clear" ? { mode } : { group_code: groupCode, mode },
  );
}

/** Place / move / unplace one answer of a multi-answer puzzle. */
export function usePlaceAnswer(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: placeAnswerRequest,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function feedsNothingRequest({ puzzleId, on, answerId }: {
  puzzleId: number;
  on: boolean;
  answerId: number | null;
}) {
  return apiSend<{ ok: boolean; warning?: string }>(`/api/puzzles/${puzzleId}/feeds_nothing`, "POST", {
    on,
    answer_id: answerId,
  });
}

/** Mark a puzzle (answerId null) or one answer as feeding nothing, or undo it. */
export function useFeedsNothing(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: feedsNothingRequest,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function setExpectedFeedingAnswersRequest({ tagGroupId, count, guess }: {
  tagGroupId: number;
  count: number | null;
  guess: boolean;
}) {
  return apiSend<{ ok: boolean }>(`/api/tag_groups/${tagGroupId}/expected_feeding_answers`, "POST", {
    count,
    guess,
  });
}

export function useSetExpectedFeedingAnswers(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: setExpectedFeedingAnswersRequest,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export interface ConvertPreview {
  orphan_count: number;
  orphan_feeders: { id: number; name: string }[];
  /** People have posted in the group's general chat, which is deleted with the group. */
  chat_used: boolean;
}

/** Read-only preview for the convert-to-feeder confirm dialog: how many feeders
 * (and which) demoting this metapuzzle would orphan, and whether the group's chat has
 * been used. Only fetched while enabled. */
export function useConvertToFeederPreview(puzzleId: number | null, enabled: boolean) {
  return useQuery({
    queryKey: ["convert-preview", puzzleId],
    queryFn: () =>
      apiGet<ConvertPreview>(`/api/puzzles/${puzzleId}/convert-to-feeder/preview`),
    enabled: enabled && puzzleId != null,
    // As useChangeTypePreview: always read on open, and quick to say it failed.
    staleTime: 0,
    gcTime: 0,
    retry: 1,
  });
}

export function useConvertToFeeder(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; orphaned?: number; warning?: string }>(
        `/api/puzzles/${puzzleId}/convert-to-feeder`,
        "POST"
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useConvertToCapstone(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; warning?: string }>(
        `/api/puzzles/${puzzleId}/convert-to-capstone`, "POST",
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useConvertToRunaround(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; warning?: string }>(
        `/api/puzzles/${puzzleId}/convert-to-runaround`, "POST",
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useDeletePuzzle(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{ ok: boolean; warning?: string }>(`/api/puzzles/${puzzleId}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export interface DeleteRoundResult {
  ok: boolean;
  failed_channels?: string[];
}

/** The delete-group body. `expected_target_id` is the target the dialog
 *  showed (the board's 0 means none, sent as null); the server refuses with
 *  409 target_changed if the group's target is different by then. */
export function deleteRoundBody(group: { target_puzzle_id: number | null }, keepPuzzles: boolean) {
  return { keep_puzzles: keepPuzzles, expected_target_id: group.target_puzzle_id || null };
}

export function useDeleteRound(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ group, keepPuzzles }: { group: BoardGroup; keepPuzzles: boolean }) =>
      apiSend<DeleteRoundResult>(`/api/tag_groups/${group.tag_group_id}`, "DELETE",
        deleteRoundBody(group, keepPuzzles)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
    // A changed target: reload so the dialog shows what a retry would delete.
    onError: (err) => {
      if (err instanceof ApiError && err.slug === "target_changed") {
        void qc.invalidateQueries({ queryKey: ["hunt", uid] });
      }
    },
  });
}

export interface ReconcileAction {
  kind: string;
  target: string;
  detail: string;
}

export interface ReconcileResult {
  ok: boolean;
  actions: ReconcileAction[];
  orphan_channels: { id: number; name: string }[];
  orphan_tabs: { id: number; title: string }[];
  // Files hunts: files in the hunt's Drive folders matching no puzzle.
  // Reported only -- never deleted, and not part of the orphan delete.
  stray_files: { id: string; name: string; url: string | null }[];
  failures: { target: string; error: string }[];
  deleted: number;
  // The orphan delete: channels and tabs it left because they belong to something now, and
  // whether it stopped because it could not check that.
  kept_channels?: number;
  kept_tabs?: number;
  in_use_unknown?: boolean;
  // How many the orphan delete could not delete; they stay listed.
  failed?: number;
  // The half that was run; the server echoes it.
  part?: ReconcilePart;
}

/** Which half of a reconcile to run: both (the default), or only one. A
 *  Discord-only run makes no Google Sheets call; a Sheets-only run changes
 *  nothing in Discord. */
export type ReconcilePart = "all" | "discord" | "sheets";

/** The reconcile request path. `part` rides beside `mode`, and is left off for
 *  both halves so that request is the one it always was. */
export function reconcilePath(uid: string, mode: string, part: ReconcilePart): string {
  const base = `/api/hunts/${uid}/reconcile?mode=${encodeURIComponent(mode)}`;
  return part === "all" ? base : `${base}&part=${encodeURIComponent(part)}`;
}

export function useReconcile(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mode, part = "all", confirmedOrphans }: {
      mode: string; part?: ReconcilePart; confirmedOrphans?: string[];
    }) =>
      apiSend<ReconcileResult>(
        reconcilePath(uid, mode, part),
        "POST",
        confirmedOrphans ? { confirmed_orphans: confirmedOrphans } : {}
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export interface MediaGcResult {
  /** Orphaned images: referenced by nothing, older than the 24h grace period. */
  count: number;
  /** Originals only — tile pyramids aren't counted, so this is a floor. */
  bytes: number;
}

export function useMediaStats(uid: string) {
  return useMutation({
    mutationFn: () => apiGet<MediaGcResult>(`/api/hunts/${uid}/media/stats`),
  });
}

export function useMediaSweep(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend<MediaGcResult & { ok: boolean }>(
      `/api/hunts/${uid}/media/sweep`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useRebuildRollup(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (roundId: number) =>
      apiSend<{ ok: boolean; error?: string }>(`/api/rollups/${roundId}/rebuild`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useRollupAnswers(roundId: number, enabled: boolean) {
  return useQuery({
    queryKey: ["rollup-answers", roundId],
    queryFn: () => apiGet<RollupAnswers>(`/api/rollups/${roundId}/answers`),
    enabled,
  });
}

export function fetchChannelMessages(channelId: string, before?: string): Promise<ChatMessage[]> {
  const qs = before ? `?before=${before}` : "";
  return apiGet<{ messages: ChatMessage[] }>(`/api/channels/${channelId}/messages${qs}`).then(
    (d) => d.messages,
  );
}

export function useEvidence(huntUid: string) {
  return useQuery({
    queryKey: ["evidence", huntUid],
    queryFn: () => apiGet<EvidenceItem[]>(`/api/evidence?hunt_uid=${huntUid}`),
    staleTime: 10_000,
  });
}

export function useUpdateEvidence(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, targetPuzzleId }: { itemId: number; targetPuzzleId: number | null }) =>
      apiSend<EvidenceItem>(`/api/evidence/${itemId}`, "PATCH", { target_puzzle_id: targetPuzzleId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["evidence", huntUid] }),
  });
}

/** Mark evidence used / not used, or `null` to follow its target's solved state.
 *  Optimistic: the row moves at once, and rolls back if the server refuses. */
export function useSetEvidenceUsed(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, used }: { itemId: number; used: boolean | null }) =>
      apiSend<EvidenceItem>(`/api/evidence/${itemId}`, "PATCH", { used }),
    onMutate: async ({ itemId, used }) => {
      await qc.cancelQueries({ queryKey: ["evidence", huntUid] });
      const previous = qc.getQueryData<EvidenceItem[]>(["evidence", huntUid]);
      if (previous) {
        qc.setQueryData(["evidence", huntUid], withEvidenceUsed(previous, itemId, used));
      }
      return { previous };
    },
    onError: (e, _v, ctx) => {
      if (ctx?.previous) qc.setQueryData(["evidence", huntUid], ctx.previous);
      notifyError(e);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["evidence", huntUid] }),
  });
}

/** Swap the image on an existing evidence row, keeping its note and its place.
 *  The previous media row is left alone server-side — see
 *  MySQLEvidenceDb.update_media. */
export function useReplaceClueImage(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, mediaId }: { itemId: number; mediaId: number | null }) =>
      apiSend<{ id: number; media_id: number | null }>(
        `/api/evidence/${itemId}`,
        "PATCH",
        { media_id: mediaId }
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["evidence", huntUid] }),
  });
}

export function useDeleteEvidence(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (itemId: number) =>
      apiSend<{ ok: boolean }>(`/api/evidence/${itemId}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["evidence", huntUid] }),
  });
}

export function useEditClueNote(huntUid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, note }: { itemId: number; note: string }) =>
      apiSend<{ id: number; note: string; target_puzzle_id: number | null }>(
        `/api/evidence/${itemId}`,
        "PATCH",
        { note }
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["evidence", huntUid] }),
  });
}

export interface HuntSettingsPatch {
  url?: string;
  start_timestamp?: number;
  /** null clears it: no end date. */
  end_timestamp?: number | null;
  username?: string;
  password?: string;
  /** null clears it. */
  team_name?: string | null;
  url_sep?: string;
  puzzle_prefix?: string;
  header_style?: "full" | "compact";
  voice_per_puzzle?: boolean;
  /** A groups hunt: ungrouped puzzles share the hunt's spreadsheet (or get a file each). */
  shared_unassigned_sheet?: boolean;
}

export function useCreatePuzzleVoice(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (puzzleId: number) =>
      apiSend<{
        ok: boolean;
        voice_channel_id: string;
        voice_url: string;
        created: boolean;
        move_members: boolean;
      }>(
        `/api/puzzles/${puzzleId}/voice`, "POST",
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useVoiceCleanup(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiSend<{ ok: boolean; removed: string[] }>(`/api/hunts/${uid}/voice-cleanup`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useUpdateHuntSettings(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: HuntSettingsPatch) =>
      apiSend<{ ok: boolean }>(`/api/hunts/${uid}/settings`, "PATCH", patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Show or hide the hunt's Canvas view (organiser level). The canvases are kept. */
export function useSetCanvasEnabled(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) =>
      apiSend<{ ok: boolean; canvas_enabled: boolean }>(`/api/hunts/${uid}/canvas`, "PATCH", { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useArchiveHunt(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (archived: boolean) =>
      apiSend<{ ok: boolean; archived: boolean }>(`/api/hunts/${uid}/archive`, "POST", { archived }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
      qc.invalidateQueries({ queryKey: ["hunts"] });
    },
  });
}

export interface ArchiveToHubResult {
  started: boolean;
  progress_channel: string | null;
}

export function useArchiveToHub(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (confirmName: string) =>
      apiSend<ArchiveToHubResult>(`/api/hunts/${uid}/archive-to-hub`, "POST", {
        confirm_name: confirmName,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** Mark this hunt finished (or not) from the team server's side. */
export function useCompleteHunt(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (complete: boolean) =>
      apiSend<CompleteResult>(`/api/hunts/${uid}/complete`, "POST", { complete }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** The hub-side equivalent, for a team hunt listed on the hub's Team servers page. */
export function useCompleteTeamHunt(guildId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ uid, complete }: { uid: string; complete: boolean }) =>
      apiSend<CompleteResult>(`/api/guilds/${guildId}/team-hunts/${uid}/complete`, "POST", {
        complete,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["team-hunts", guildId] }),
  });
}

/** Archive every team of a multi-team hunt; runs in the background. */
export function useArchiveMultiTeam(guildId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, confirmName }: { id: number; confirmName: string }) =>
      apiSend<{ ok: boolean; started: boolean }>(
        `/api/guilds/${guildId}/multi-team/${id}/archive`,
        "POST",
        { confirm_name: confirmName },
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["team-hunts", guildId] }),
  });
}

export function useSetupStatus(guildId: number | null) {
  return useQuery({
    queryKey: ["guild-setup", guildId],
    queryFn: () => apiGet<SetupStatus>(`/api/guilds/${guildId}/setup`),
    enabled: guildId !== null,
  });
}

export function useRunSetup(guildId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: unknown) =>
      apiSend<SetupResult>(`/api/guilds/${guildId}/setup`, "POST", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guild-setup", guildId] }),
  });
}

export function useCreateSolvedSheet(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiSend<{ ok: boolean; solved_sheet_id: string }>(`/api/hunts/${uid}/solved-sheet`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useSetSheetMode(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sheet_mode: "tabs" | "files" | "groups") =>
      apiSend<{ ok: boolean; sheet_mode: "tabs" | "files" | "groups" }>(
        `/api/hunts/${uid}/sheet-mode`, "PATCH", { sheet_mode }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

export function useAdminGuilds() {
  return useQuery({
    queryKey: ["guilds", "admin"],
    queryFn: () => apiGet<{ guilds: Guild[] }>("/api/guilds?admin=1").then((d) => d.guilds),
    staleTime: 60_000,
  });
}

export function useGuildSettings(guildId: number | null) {
  return useQuery({
    queryKey: ["guild-settings", guildId],
    queryFn: () =>
      apiGet<GuildSettingsResponse>(`/api/guilds/${guildId}/settings`),
    enabled: guildId !== null,
  });
}

export function useTeamHunts(guildId: number | null) {
  return useQuery({
    queryKey: ["team-hunts", guildId],
    queryFn: () =>
      apiGet<{ hunts: TeamHuntSummary[] }>(`/api/guilds/${guildId}/team-hunts`),
    enabled: guildId !== null,
  });
}

export function useTeamHunt(guildId: number | null, uid: string | null) {
  return useQuery({
    queryKey: ["team-hunt", guildId, uid],
    queryFn: () =>
      apiGet<TeamHuntDetail>(`/api/guilds/${guildId}/team-hunts/${uid}`),
    enabled: guildId !== null && uid !== null,
  });
}

export function useUpdateGuildSettings(guildId: number | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: GuildSettingsPatch) =>
      apiSend<{ ok: boolean }>(`/api/guilds/${guildId}/settings`, "PATCH", patch),
    // The tiers block is derived server-side from what we just wrote, so refetch
    // rather than patching the cache by hand.
    onSuccess: () => qc.invalidateQueries({ queryKey: ["guild-settings", guildId] }),
  });
}

/** Start copying the hub's emoji to this team server (the dashboard's
 *  !copy_emoji). The reply comes at once: the copy runs on the server and its
 *  result is posted in the named channel. */
export function useCopyEmoji(guildId: number | null) {
  return useMutation({
    mutationFn: () =>
      apiSend<{ ok: boolean; hub: string; channel: string }>(
        `/api/guilds/${guildId}/copy-emoji`, "POST"),
  });
}

export interface CreateHuntPayload {
  guild_id: number;
  name: string;
  url: string;
  start_timestamp: number;
  /** Omitted = no end date. */
  end_timestamp?: number;
  role_name?: string;
  team_name?: string;
  username?: string;
  password?: string;
  create_solved_sheet?: boolean;
  sheet_mode?: "tabs" | "files" | "groups";
  header_style?: "full" | "compact";
  voice_per_puzzle?: boolean;
  /** A groups hunt: false gives each ungrouped puzzle a spreadsheet of its own. */
  shared_unassigned_sheet?: boolean;
  // Set on the second attempt after the backend asks to confirm reusing an
  // existing role (needs_confirm: "existing_role").
  confirm_existing_role?: boolean;
}

// A successful create returns { uid }, optionally with warning: "role_not_applied"
// (hunt created but couldn't be gated). A 200 with needs_confirm: "existing_role"
// means the named role already exists and the caller must re-POST with
// confirm_existing_role: true. (apiSend only treats non-2xx as errors, so this
// confirm signal arrives here as a normal result.)
export interface CreateHuntResult {
  uid?: string;
  warning?: string;
  // Set when the guild gates the Organiser tier: who can create rounds/metas.
  organiser_reminder?: string;
  needs_confirm?: string;
  message?: string;
}

export function useCreateHunt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: CreateHuntPayload) =>
      apiSend<CreateHuntResult>("/api/hunts", "POST", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunts"] }),
  });
}

// Gate an open hunt behind a team role. Mirrors useReconcile's "resubmit with a
// confirm flag" shape: on needs_confirm the caller re-runs with confirmExisting.
export interface SetHuntRoleResult {
  ok?: boolean;
  failed_categories?: string[];
  needs_confirm?: string;
  message?: string;
}

export function useSetHuntRole(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ roleName, confirmExisting }: { roleName: string; confirmExisting?: boolean }) =>
      apiSend<SetHuntRoleResult>(
        `/api/hunts/${uid}/role`,
        "POST",
        confirmExisting
          ? { role_name: roleName, confirm_existing_role: true }
          : { role_name: roleName }
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

/** The server's roles this hunt can be moved to (admins). */
export function useHuntRoles(uid: string, enabled: boolean) {
  return useQuery({
    queryKey: ["hunt-roles", uid],
    queryFn: () => apiGet<{ roles: RoleChoice[] }>(`/api/hunts/${uid}/roles`),
    enabled,
    staleTime: 0,
  });
}

export function useChangeHuntRole(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (roleId: string) =>
      apiSend<SetHuntRoleResult>(`/api/hunts/${uid}/role`, "POST", { role_id: roleId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunt", uid] }),
  });
}

// --- Hunt admin page -----------------------------------------------------------

export function useAdminHunts(enabled: boolean) {
  return useQuery({
    queryKey: ["hunt-admin"],
    queryFn: () => apiGet<{ hunts: AdminHunt[] }>("/api/admin/hunts"),
    enabled,
  });
}

export function useAdminHuntRoles(uid: string | null) {
  return useQuery({
    queryKey: ["hunt-admin-roles", uid],
    queryFn: () => apiGet<{ roles: RoleChoice[] }>(`/api/admin/hunts/${uid}/roles`),
    enabled: uid !== null,
    staleTime: 0,
  });
}

export type HuntAdminAction =
  | { kind: "role"; uid: string; roleId: string }
  | { kind: "archive"; uid: string; archived: boolean }
  | { kind: "hubArchive"; uid: string; confirmName: string }
  | { kind: "delete"; uid: string; confirmName: string };

export function useHuntAdminAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: HuntAdminAction) => {
      const base = `/api/admin/hunts/${a.uid}`;
      type Result = { failed_count?: number; posted?: boolean };
      if (a.kind === "role") return apiSend<Result>(`${base}/role`, "POST", { role_id: a.roleId });
      if (a.kind === "archive") return apiSend<Result>(`${base}/archive`, "POST", { archived: a.archived });
      if (a.kind === "hubArchive") {
        return apiSend<Result>(`${base}/archive-to-hub`, "POST", { confirm_name: a.confirmName });
      }
      return apiSend<Result>(base, "DELETE", { confirm_name: a.confirmName });
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["hunt-admin"] });
      qc.invalidateQueries({ queryKey: ["hunts"] });
    },
  });
}

export function useDeleteHunt(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend<{ ok: boolean; failed_channels?: string[] }>(`/api/hunts/${uid}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hunts"] }),
  });
}

// --- Canvases and regions ---------------------------------------------------

export function useCanvases(uid: string | undefined) {
  return useQuery({
    queryKey: ["canvases", uid],
    queryFn: () => apiGet<{ canvases: HuntCanvas[] }>(`/api/hunts/${uid}/canvases`),
    enabled: !!uid,
  });
}

export function useCreateCanvas(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mediaId, name, note }: { mediaId: number; name: string; note?: string }) =>
      apiSend<HuntCanvas>(`/api/hunts/${uid}/canvases`, "POST", {
        media_id: mediaId,
        name,
        note: note ?? null,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["canvases", uid] }),
  });
}

export function useUpdateCanvas(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ canvasId, name, note }: { canvasId: number; name?: string; note?: string | null }) =>
      apiSend<HuntCanvas>(`/api/canvases/${canvasId}`, "PATCH", { name, note }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["canvases", uid] }),
  });
}

export function useDeleteCanvas(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (canvasId: number) =>
      apiSend<{ ok: boolean }>(`/api/canvases/${canvasId}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["canvases", uid] }),
  });
}

/** Rebuild the tile pyramid for a canvas whose tiling failed, or which is
 *  stuck 'pending' because the process died mid-build. Returns 409 if the
 *  canvas is not in one of those two states. */
export function useRetileCanvas(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (canvasId: number) =>
      apiSend<{ ok: boolean; tile_status: string }>(`/api/canvases/${canvasId}/retile`, "POST"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["canvases", uid] }),
  });
}

/** puzzle_id and role always travel together — the API rejects a half-set
 *  link with a 400. */
type RegionLink = {
  puzzle_id?: number | null;
  role?: RegionRole | null;
};

/** Everything a region write accepts: its own fields plus the puzzle link. */
type RegionWrite = RegionLink & {
  shape?: RegionShape;
  label?: string;
  note?: string | null;
};

export function useCreateRegion(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ canvasId, ...body }: { canvasId: number } & RegionWrite) =>
      apiSend<CanvasRegion>(`/api/canvases/${canvasId}/regions`, "POST", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["canvases", uid] }),
  });
}

export function useUpdateRegion(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ canvasId, regionId, ...body }:
      { canvasId: number; regionId: number } & RegionWrite) =>
      apiSend<CanvasRegion>(`/api/canvases/${canvasId}/regions/${regionId}`, "PATCH", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["canvases", uid] });
      // An informs link creates or drops an evidence row, so the evidence views
      // are stale too.
      qc.invalidateQueries({ queryKey: ["evidence", uid] });
    },
  });
}

export function useDeleteRegion(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ canvasId, regionId }: { canvasId: number; regionId: number }) =>
      apiSend<{ ok: boolean }>(`/api/canvases/${canvasId}/regions/${regionId}`, "DELETE"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["canvases", uid] });
      qc.invalidateQueries({ queryKey: ["evidence", uid] });
    },
  });
}

/** One image's mark list. Used as both the query key and the mutation key, so
 *  "is anything still saving on this image" is one isMutating call. */
export const markupKey = (mediaId: number | null) => ["markup", mediaId] as const;

/** What a client knows about the live mark stream.
 *
 *  The server numbers every change to an image's marks (`seq`, one more each
 *  time), and a fetched list says which number it is current to. So:
 *  - a change numbered at or below what the list already reflects is skipped;
 *  - a number skipped means a change was missed, and that image refetches;
 *  - a mark keeps the number of the change that last set it, and an older copy
 *    (a save's answer arriving after someone else's later change) loses.
 *
 *  `log` is the changes seen, so a fetch that was in flight when one arrived
 *  can apply it again on top of its (possibly older) result; `n` counts them
 *  in arrival order, for a server that sends no numbers. Only the recent tail
 *  is kept. `last` is the newest change number reflected, per image. */
type MarkupSync = {
  log: { n: number; seq?: number; mediaId: number; change: MarkupChange }[];
  n: number;
  last: Map<number, number>;
};
const markupSyncs = new WeakMap<QueryClient, MarkupSync>();
function markupSync(qc: QueryClient): MarkupSync {
  let sync = markupSyncs.get(qc);
  if (!sync) {
    sync = { log: [], n: 0, last: new Map() };
    markupSyncs.set(qc, sync);
  }
  return sync;
}
/** Every mounted useMarkup subscribes, and the stream hands each of them the
 *  same event object — handle each one once. */
const handledEvents = new WeakSet<object>();

/** Apply one live event to the cached mark lists. Mark changes go straight
 *  into the cache: no refetch, which is what kept viewers starved when several
 *  people drew at once (each new event cancelled the refetch in flight). A
 *  refetch happens only when changes may have been missed: on a (re)connect,
 *  when the server says it dropped some ("resync"), or when a change number
 *  was skipped — and then only for that image. */
export function handleMarkupEvent(qc: QueryClient, ev: ActivityEvent) {
  if (handledEvents.has(ev)) return;
  handledEvents.add(ev);
  if (ev.type === "ready" || ev.type === "resync") {
    void qc.invalidateQueries({ queryKey: ["markup"] });
    return;
  }
  if (ev.type !== "markup" || ev.media_id == null) return;
  const { seq } = ev;
  const change: MarkupChange | null =
    ev.op === "upsert" && ev.mark
      ? { op: "upsert", mark: seq == null ? ev.mark : { ...ev.mark, seq }, client_token: ev.client_token }
      : ev.op === "delete" && ev.mark_id != null ? { op: "delete", mark_id: ev.mark_id }
      : null;
  if (!change) return;
  const sync = markupSync(qc);
  const last = sync.last.get(ev.media_id);
  // Already in the list: the fetch that set `last` was current to at least here.
  if (seq != null && last != null && seq <= last) return;
  sync.n += 1;
  sync.log.push({ n: sync.n, seq, mediaId: ev.media_id, change });
  if (sync.log.length > 500) sync.log.splice(0, sync.log.length - 500);
  const missed = seq != null && last != null && seq > last + 1;
  if (seq != null && last != null) sync.last.set(ev.media_id, seq);
  const key = markupKey(ev.media_id);
  if (qc.getQueryData(key) !== undefined) {
    qc.setQueryData<MarkCache>(key, (old) => applyMarkupChange(old, change));
  }
  if (missed) void qc.invalidateQueries({ queryKey: key });
}

/** Fetch an image's marks and make the result current: this tab's marks still
 *  saving stay, and changes newer than the fetched list are re-applied. */
export async function fetchMarkup(qc: QueryClient, mediaId: number): Promise<MediaMark[]> {
  const sync = markupSync(qc);
  const since = sync.n;
  const res = await apiGetResponse(`/api/media/${mediaId}/markup`);
  const header = res.headers.get("X-Markup-Seq");
  // The change number this list is current to; absent from an older server.
  const upTo = header != null && /^\d+$/.test(header) ? Number(header) : undefined;
  let fresh = (await res.json()) as MediaMark[];
  if (upTo != null) fresh = fresh.map((m) => ({ ...m, seq: upTo }));
  // Changes the list may not include: numbered after it, or (with no numbers
  // to go by) any that arrived while the fetch was in flight.
  const during = sync.log.filter((e) => e.mediaId === mediaId
    && (upTo != null && e.seq != null ? e.seq > upTo : e.n > since));
  if (upTo != null) {
    let last = upTo;
    let missed = false;
    for (const e of during) {
      if (e.seq == null) continue;
      if (e.seq > last + 1) missed = true;
      if (e.seq > last) last = e.seq;
    }
    sync.last.set(mediaId, Math.max(last, sync.last.get(mediaId) ?? 0));
    // One went missing between the list and the changes seen since: again.
    if (missed) setTimeout(() => void qc.invalidateQueries({ queryKey: markupKey(mediaId) }), 0);
  }
  return mergeFetched(fresh, qc.getQueryData<MarkCache>(markupKey(mediaId)), during.map((e) => e.change));
}

export function useMarkup(mediaId: number | null) {
  const qc = useQueryClient();
  useEffect(() => (mediaId == null ? undefined : subscribeActivity((ev) => handleMarkupEvent(qc, ev))),
    [qc, mediaId]);
  return useQuery({
    queryKey: markupKey(mediaId),
    queryFn: () => fetchMarkup(qc, mediaId!),
    enabled: mediaId != null,
  });
}

/** Saves are optimistic: each hook edits the cached list before the request
 *  goes, and the server's answer (or a failure) settles it. Without this every
 *  stroke vanished on pointer-up and came back a POST plus a refetch later —
 *  a few hundred ms for solvers across the Atlantic from the server. Nothing
 *  refetches afterwards: the answer, and every other tab's live event, carry
 *  the saved mark. */
type MarkCache = MediaMark[] | undefined;

export type CreateMarkVars = {
  mark: MarkPayload;
  style: Partial<MarkStyle>;
  /** The id the mark is drawn under until the save returns; nextPendingId().
   *  The caller picks it so it can tell when its mark is on screen. */
  pendingId: number;
};

/** The create-mark request on its own, for a caller whose media id is not known until after render. */
export function createMarkRequest(mediaId: number, mark: MarkPayload, style: Partial<MarkStyle>, clientToken?: string) {
  return apiSend<MediaMark>(`/api/media/${mediaId}/markup`, "POST",
    clientToken === undefined ? { mark, style } : { mark, style, client_token: clientToken });
}

export function createMarkOptions(qc: QueryClient, mediaId: number) {
  const key = markupKey(mediaId);
  return {
    mutationKey: key,
    mutationFn: ({ mark, style, pendingId }: CreateMarkVars) =>
      createMarkRequest(mediaId, mark, style, pendingToken(pendingId)),
    onMutate: async ({ mark, style, pendingId }: CreateMarkVars) => {
      qc.setQueryData<MarkCache>(key, (old) => withMark(old, pendingMark(mediaId, pendingId, mark, style)));
    },
    onSuccess: (saved: MediaMark, { pendingId }: CreateMarkVars) => {
      qc.setQueryData<MarkCache>(key, (old) => replaceMark(old, pendingId, saved));
    },
    onError: (_e: unknown, { pendingId }: CreateMarkVars) => {
      qc.setQueryData<MarkCache>(key, (old) => withoutMark(old, pendingId));
    },
  };
}

export function useCreateMark(mediaId: number) {
  const qc = useQueryClient();
  return useMutation(createMarkOptions(qc, mediaId));
}

/** Post a rendered snapshot to Discord. `form` comes from buildPostForm. */
export function usePostImage(mediaId: number) {
  return useMutation({
    mutationFn: (form: FormData) =>
      apiUpload<{ id: string }>(`/api/media/${mediaId}/post`, form),
  });
}

export type UpdateMarkVars = { markId: number } & MarkPatch;

export function updateMarkOptions(qc: QueryClient, mediaId: number) {
  const key = markupKey(mediaId);
  return {
    mutationKey: key,
    mutationFn: ({ markId, style, text, points, piece }: UpdateMarkVars) =>
      apiSend<MediaMark>(`/api/media/${mediaId}/markup/${markId}`, "PATCH", { style, text, points, piece }),
    onMutate: async ({ markId, ...patch }: UpdateMarkVars) => {
      const before = qc.getQueryData<MarkCache>(key)?.find((m) => m.id === markId);
      qc.setQueryData<MarkCache>(key, (old) => patchMark(old, markId, patch));
      return { before };
    },
    // Not if the list already holds a later change to this mark (someone
    // else's, whose live event overtook this answer): the newer one stays.
    onSuccess: (saved: MediaMark) => {
      qc.setQueryData<MarkCache>(key, (old) => settleMark(old, saved));
    },
    // Put back only this mark as it was, not a snapshot of the whole list: a
    // snapshot would also undo any other save that landed in the meantime.
    // And not over a change that arrived since, which is newer than `before`.
    onError: (_e: unknown, { markId }: UpdateMarkVars, ctx: { before?: MediaMark } | undefined) => {
      const before = ctx?.before;
      if (!before) return;
      qc.setQueryData<MarkCache>(key, (old) =>
        (old ?? []).map((m) => (m.id === markId && m.seq === before.seq ? before : m)));
    },
  };
}

export function useUpdateMark(mediaId: number) {
  const qc = useQueryClient();
  return useMutation(updateMarkOptions(qc, mediaId));
}

export function deleteMarkOptions(qc: QueryClient, mediaId: number) {
  const key = markupKey(mediaId);
  return {
    mutationKey: key,
    mutationFn: (markId: number) =>
      apiSend<{ ok: boolean }>(`/api/media/${mediaId}/markup/${markId}`, "DELETE"),
    onMutate: async (markId: number) => {
      const list = qc.getQueryData<MarkCache>(key) ?? [];
      const at = list.findIndex((m) => m.id === markId);
      qc.setQueryData<MarkCache>(key, (old) => withoutMark(old, markId));
      return { removed: at < 0 ? undefined : { mark: list[at], at } };
    },
    // A refused erase puts the mark back where it was in the stacking order.
    // Not on a 404: the mark is already gone (someone else erased it first),
    // and putting it back would leave ink here that nobody can remove. Nor if
    // it is already back, from a refetch that landed while the erase was out.
    onError: (e: unknown, markId: number,
              ctx: { removed?: { mark: MediaMark; at: number } } | undefined) => {
      const removed = ctx?.removed;
      if (!removed) return;
      if (e instanceof ApiError && e.status === 404) return;
      qc.setQueryData<MarkCache>(key, (old) => {
        const list = [...(old ?? [])];
        if (list.some((m) => m.id === markId)) return list;
        list.splice(Math.min(removed.at, list.length), 0, removed.mark);
        return list;
      });
    },
  };
}

export function useDeleteMark(mediaId: number) {
  const qc = useQueryClient();
  return useMutation(deleteMarkOptions(qc, mediaId));
}

// --- Picture captions ----------------------------------------------------

export interface MediaInfo {
  id: number;
  caption: string | null;
}

export function useMediaInfo(mediaId: number | null) {
  return useQuery({
    queryKey: ["media-info", mediaId],
    queryFn: () => apiGet<MediaInfo>(`/api/media/${mediaId}/info`),
    enabled: mediaId != null,
  });
}

/** The caption request on its own, for a caller whose media id is not known until after render. */
export function updateCaptionRequest(mediaId: number, caption: string) {
  return apiSend<MediaInfo>(`/api/media/${mediaId}`, "PATCH", { caption });
}

/** Set (or, with "", clear) a picture's caption. The drawer's image lists carry
 *  captions too, so those refetch. */
export function useUpdateCaption(mediaId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (caption: string) => updateCaptionRequest(mediaId, caption),
    onSuccess: (info) => {
      qc.setQueryData(["media-info", mediaId], info);
      qc.invalidateQueries({ queryKey: ["puzzle-images"] });
    },
  });
}

// --- Puzzle images -------------------------------------------------------

export function usePuzzleImages(puzzleId: number | null) {
  return useQuery({
    queryKey: ["puzzle-images", puzzleId],
    queryFn: () => apiGet<PuzzleImage[]>(`/api/puzzles/${puzzleId}/images`),
    enabled: puzzleId != null,
  });
}

export function useAttachPuzzleImage(puzzleId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (mediaId: number) =>
      apiSend<PuzzleImage>(`/api/puzzles/${puzzleId}/images`, "POST", { media_id: mediaId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["puzzle-images", puzzleId] }),
  });
}

export function useReorderPuzzleImages(puzzleId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (orderedIds: number[]) =>
      apiSend<PuzzleImage[]>(`/api/puzzles/${puzzleId}/images`, "PATCH", { ordered_ids: orderedIds }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["puzzle-images", puzzleId] }),
  });
}

export function useDetachPuzzleImage(puzzleId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (imageId: number) =>
      apiSend<{ ok: boolean }>(`/api/puzzles/${puzzleId}/images/${imageId}`, "DELETE"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["puzzle-images", puzzleId] }),
  });
}

export function useCreatePuzzleFromRegion(uid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ canvasId, regionId, name, roundId, role, acceptChannelSuffix }: {
      canvasId: number; regionId: number; name: string; roundId: number | null;
      role: RegionRole; acceptChannelSuffix?: boolean;
    }) =>
      apiSend<CanvasRegion>(
        `/api/canvases/${canvasId}/regions/${regionId}/create-puzzle`, "POST", {
          // Omitting round_id (rather than sending null) is what the API reads as
          // "no round" — an unattached, hunt-level puzzle.
          ...(roundId ? { name, round_id: roundId, role } : { name, role }),
          ...(acceptChannelSuffix ? { accept_channel_suffix: true } : {}),
        }),
    onSuccess: () => {
      // A new puzzle with a channel and a sheet tab: the board is stale too.
      qc.invalidateQueries({ queryKey: ["canvases", uid] });
      qc.invalidateQueries({ queryKey: ["hunt", uid] });
    },
  });
}

export function useOcrCanvasRegion() {
  return useMutation({
    mutationFn: ({ canvasId, shape }: { canvasId: number; shape: RegionShape }) =>
      apiSend<{ text: string }>(`/api/canvases/${canvasId}/ocr-preview`, "POST", { shape }),
  });
}

/** Text from an image already stored (a logged clue's picture), for a clue logged
 *  without extracting it or from Discord's !clue. Writes nothing. */
export function useOcrStoredMedia() {
  return useMutation({
    mutationFn: (mediaId: number) =>
      apiSend<{ text: string }>(`/api/media/${mediaId}/ocr`, "POST"),
  });
}

export function useOcrEvidenceImage(huntUid: string) {
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiUpload<{ text: string }>(`/api/hunts/${huntUid}/evidence/ocr-preview`, form);
    },
  });
}
