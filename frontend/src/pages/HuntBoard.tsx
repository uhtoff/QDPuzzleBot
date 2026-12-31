import { memo, useCallback, useEffect, useMemo, useRef, useState, useTransition } from "react";
import {
  Accordion,
  Anchor,
  Badge,
  Box,
  Button,
  Center,
  Group,
  Loader,
  Progress,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { notifications } from "@mantine/notifications";
import { IconArrowLeft, IconBrowserX } from "@tabler/icons-react";
import { givenWritesInFlight, useEvidence, useHunt, useMe } from "../api";
import { solveToast } from "../lib/solveToast";
import { boardLinkFromMessage, closeSolved, extensionSupports } from "../lib/extension";
import { DEFAULT_VIEW, boardViews, type BoardView } from "../lib/boardViews";
import { loadView, saveView } from "../lib/viewStorage";
import { boardGroupRows, filterActive, type PuzzleFilter } from "../lib/puzzleFilter";
import { PuzzleFilterBar } from "../components/PuzzleFilterBar";
import { loadFilter, saveFilter } from "../lib/filterStorage";
import { loadSort, saveSort } from "../lib/sortStorage";
import type { PuzzleSort } from "../lib/puzzleSort";
import { PuzzleSortControls } from "../components/PuzzleSortControls";
import { useQueryClient } from "@tanstack/react-query";
import { BoardGroup } from "../components/BoardGroup";
import { PuzzleTable } from "../components/PuzzleTable";
import { DragBoard } from "../components/DragBoard";
import { MatchingPanel } from "../components/MatchingPanel";
import { CreateControls } from "../components/CreateControls";
import { PuzzleDrawer } from "../components/PuzzleDrawer";
import { MarkupModal } from "../components/MarkupModal";
import { drawerSearch, isOwnAddress, parseBoardLink } from "../lib/deepLink";
import { completeLabel } from "../lib/completeBadge";
import { ARCHIVED_NOTICE, IMAGE_GONE_NOTICE, imageOnlyLinkLive, resolveDeepLink } from "../lib/stripItems";
import { ChatViewer } from "../components/ChatViewer";
import { SolveModal } from "../components/PuzzleEditCells";
import { EvidencePanel } from "../components/EvidencePanel";
import { CanvasPanel } from "../components/CanvasPanel";
import { CanvasTogglePanel } from "../components/CanvasTogglePanel";
import { ReconcilePanel } from "../components/ReconcilePanel";
import { UnregisteredTabsPanel } from "../components/UnregisteredTabsPanel";
import { MediaSweepPanel } from "../components/MediaSweepPanel";
import { HuntInfoPanel } from "../components/HuntInfoPanel";
import { AdminSettingsPanel } from "../components/AdminSettingsPanel";
import { VoiceBadge } from "../components/VoiceBadge";
import { GateHuntPanel } from "../components/GateHuntPanel";
import { ManageSection } from "../components/ManageSection";
import { useActivityFeed, type LiveActivity } from "../hooks/useActivityFeed";
import { useVoiceFeed } from "../hooks/useVoiceFeed";
import { setPresenceClaim } from "../hooks/activityStream";
import { presenceClaim } from "../lib/presence";
import { usePresenceFeed } from "../hooks/usePresenceFeed";
import type { LivePresence } from "../lib/presence";
import { useLingering } from "../hooks/useLingering";
import {
  applyOverrides,
  deriveOverrides,
  loadCollapse,
  saveCollapse,
  type CollapseOverrides,
} from "../lib/groupCollapse";
import { huntVoiceCount, type LiveVoice } from "../lib/voice";
import { useViewAs, applyViewAs } from "../context/ViewAsContext";
import type { HuntDetail, Puzzle } from "../types";
import { ChannelNamesContext } from "../components/DiscordMarkdown";
import { ExtensionUpdateNotice } from "../components/ExtensionUpdateNotice";
import { channelNamesFromBoard } from "../lib/discordLinks";
import { isRealGroup } from "../lib/placements";
import { miniBadges, type MiniBadges } from "../lib/matching";
import "./HuntBoard.css";

interface BoardByGroupViewProps {
  data: HuntDetail;
  badges: MiniBadges;
  allPuzzles: Puzzle[];
  filter: PuzzleFilter;
  onChangeFilter: (next: PuzzleFilter) => void;
  /** This view's own sort, applied within each group. */
  sort: PuzzleSort;
  onSortChange: (next: PuzzleSort) => void;
  /** Remembered open/collapse choices (see lib/groupCollapse). */
  collapse: CollapseOverrides;
  onCollapseChange: (next: CollapseOverrides) => void;
  /** Open groups while a search is typed: not remembered, null = all matches open. */
  searchOpen: string[] | null;
  onSearchOpenChange: (next: string[]) => void;
  live: Record<string, LiveActivity>;
  voice: LiveVoice;
  presence: LivePresence;
  isNarrow: boolean;
  onSolve: (puzzle: Puzzle) => void;
  onOpenNotes: (puzzle: Puzzle) => void;
  onOpenChat: (puzzle: Puzzle) => void;
}

const BoardByGroupView = memo(function BoardByGroupView({
  data,
  badges,
  allPuzzles,
  filter,
  onChangeFilter,
  sort,
  onSortChange,
  collapse,
  onCollapseChange,
  searchOpen,
  onSearchOpenChange,
  live,
  voice,
  presence,
  isNarrow,
  onSolve,
  onOpenNotes,
  onOpenChat,
}: BoardByGroupViewProps) {
  // Bare groups (no puzzles) are drop targets for the Arrange view only —
  // hide them from the board summary so it isn't cluttered with empties.
  // Arrange keeps Unassigned Feeders far left; the By-group summary instead
  // places it below unsolved targets and plain groups but above solved
  // targets (which sink to the bottom).
  const { filtering, rowsByGroup, shownCount, boardGroups, defaultOpen } = useMemo(() => {
    const isFiltering = filterActive(filter);
    // While filtering, each group's own rows (see boardGroupRows): a group matching by
    // name shows everything; otherwise puzzles match on their own name or answer.
    const rowsMap = new Map(
      data.board.map((g) => [g.tag_group_id, boardGroupRows(g.name, g.puzzles, filter)]),
    );
    const withPuzzles = data.board.filter((g) => (rowsMap.get(g.tag_group_id) ?? []).length > 0);
    const count = new Set(
      withPuzzles.flatMap((g) => (rowsMap.get(g.tag_group_id) ?? []).map((p) => p.id)),
    ).size;
    // Unassigned Feeders, then Feeds Nothing, sit together in the one slot.
    const unassigned = [
      ...withPuzzles.filter((g) => g.bucket === "unassigned"),
      ...withPuzzles.filter((g) => g.bucket === "feeds_nothing"),
    ];
    const rest = withPuzzles.filter((g) => isRealGroup(g));
    const firstSolved = rest.findIndex((g) => g.target_solved);
    const at = firstSolved === -1 ? rest.length : firstSolved;
    const ordered = [...rest.slice(0, at), ...unassigned, ...rest.slice(at)];
    // Filtering opens every group with a match, solved ones included.
    const defOpen = ordered
      .filter((g) => isFiltering || !g.target_solved)
      .map((g) => String(g.tag_group_id));
    return {
      filtering: isFiltering,
      rowsByGroup: rowsMap,
      shownCount: count,
      boardGroups: ordered,
      defaultOpen: defOpen,
    };
  }, [data.board, filter]);

  // A typed search is a temporary "find it" mode: every match opens, and
  // opening or collapsing there is not remembered. Otherwise the person's
  // remembered choices adjust the default.
  const searching = filter.search.trim() !== "";
  const visibleIds = useMemo(() => boardGroups.map((g) => String(g.tag_group_id)), [boardGroups]);
  const effectiveOpen = useMemo(
    () => (searching ? searchOpen ?? defaultOpen : applyOverrides(defaultOpen, visibleIds, collapse)),
    [searching, searchOpen, defaultOpen, visibleIds, collapse],
  );
  const openSet = useMemo(() => new Set(effectiveOpen), [effectiveOpen]);
  const onOpenGroupsChange = useCallback(
    (next: string[]) => {
      if (searching) onSearchOpenChange(next);
      else onCollapseChange(deriveOverrides(collapse, defaultOpen, visibleIds, next));
    },
    [searching, onSearchOpenChange, onCollapseChange, collapse, defaultOpen, visibleIds],
  );

  return (
    <Stack gap="xs">
      <PuzzleFilterBar
        puzzles={allPuzzles}
        filter={filter}
        onChange={onChangeFilter}
        shown={filtering ? shownCount : allPuzzles.length}
        total={allPuzzles.length}
        sortActive={!!sort}
        end={
          <Anchor component="button" type="button" size="sm" onClick={() => onOpenGroupsChange([])}>
            Collapse all
          </Anchor>
        }
      >
        <PuzzleSortControls picker sort={sort} onChange={onSortChange} />
      </PuzzleFilterBar>
      {filtering && boardGroups.length === 0 && (
        <Text c="dimmed" size="sm">No puzzles match.</Text>
      )}
      <Accordion
        variant="separated"
        multiple
        value={effectiveOpen}
        onChange={onOpenGroupsChange}
      >
        {boardGroups.map((g) => {
          const idStr = String(g.tag_group_id);
          return (
            <BoardGroup
              key={g.tag_group_id}
              group={g}
              detail={data}
              badges={badges}
              live={live}
              voice={voice}
              presence={presence}
              isOpen={openSet.has(idStr)}
              isNarrow={isNarrow}
              onSolve={onSolve}
              onOpenNotes={onOpenNotes}
              onOpenChat={onOpenChat}
              rows={filtering ? rowsByGroup.get(g.tag_group_id) : undefined}
              sort={sort}
            />
          );
        })}
      </Accordion>
    </Stack>
  );
});

/** Presence: an open drawer counts on its puzzle while this tab is the front tab. (Mark-up
 *  opens from the drawer's strip, so it is the same puzzle and needs no claim of its own.) */
function PresenceClaim({ channelId }: { channelId: string | null }) {
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  useEffect(() => {
    const onChange = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, []);
  useEffect(() => {
    setPresenceClaim(presenceClaim({ visible, drawerChannelId: channelId }));
  }, [visible, channelId]);
  useEffect(() => () => setPresenceClaim([]), []);
  return null;
}

export default function HuntBoard() {
  const { uid } = useParams();
  const { data: rawData, isLoading, error } = useHunt(uid);
  // Shared cache with the strip and Evidence view; used to check image-only deep links.
  const { data: evidence, isPending: evidencePending } = useEvidence(uid ?? "");
  const { viewAs } = useViewAs();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const live = useActivityFeed((u, event) => {
    if (u === uid) {
      // A solve's push carries the line it was announced with: shown from the
      // event itself, so no tab asks the server for anything more.
      const toast = solveToast(event.solved, me?.id);
      if (toast) notifications.show({ ...toast, color: "green", autoClose: 6000 });
      // Not while this tab has a given-answer write in flight: the refetch would
      // take the later taps' shown state off the screen. The last write to
      // settle refetches the board itself (api.ts, givenWritesInFlight).
      if (!givenWritesInFlight(uid)) qc.invalidateQueries({ queryKey: ["hunt", uid] });
      qc.invalidateQueries({ queryKey: ["evidence", uid] });
      qc.invalidateQueries({ queryKey: ["canvases", uid] });
      // Puzzle images are keyed by puzzle id, not by hunt, so they need a
      // PREFIX invalidation — react-query matches partial keys. Without it the
      // server's push arrives and every client ignores it. At most one of these
      // queries is mounted (the open drawer), so the whole prefix is cheap.
      // Mark-up is NOT refreshed here: mark changes send their own "markup"
      // event naming the image, which useMarkup listens for, and a board event
      // from unrelated activity must not refetch a list mid-stroke.
      qc.invalidateQueries({ queryKey: ["puzzle-images"] });
    }
  });
  const voice = useVoiceFeed();
  const presence = usePresenceFeed();
  // Separate immediate selection (so the SegmentedControl responds on frame 1)
  // from the transition-deferred panel switch, and keep visited puzzle-board
  // tabs mounted so switching back is an instant CSS toggle.
  const [selectedView, setSelectedView] = useState<BoardView>(() => loadView(uid));
  const [renderedView, setRenderedView] = useState<BoardView>(() => loadView(uid));
  const [visitedViews, setVisitedViews] = useState<Set<BoardView>>(() => new Set([loadView(uid)]));
  const [isPending, startTransition] = useTransition();

  const [notesPuzzleId, setNotesPuzzleId] = useState<number | null>(null);
  // Deep link (?puzzle=&image=): media for the drawer's strip to open, and a
  // board-level editor for an image link that names no puzzle.
  const [searchParams, setSearchParams] = useSearchParams();
  const [deepMediaId, setDeepMediaId] = useState<number | null>(null);
  const [boardMediaId, setBoardMediaId] = useState<number | null>(null);
  const [chatPuzzleId, setChatPuzzleId] = useState<number | null>(null);
  const [solvePuzzleId, setSolvePuzzleId] = useState<number | null>(null);
  // By-group open/collapse choices, remembered per hunt in this browser.
  const [collapse, setCollapse] = useState<CollapseOverrides>(() => loadCollapse(uid));
  const [searchOpen, setSearchOpen] = useState<string[] | null>(null);
  const isNarrow = useMediaQuery("(max-width: 768px)") ?? false;
  // Where the view tabs give way to the view picker (Mantine's md, 62em).
  const belowTabs = useMediaQuery("(max-width: 61.99em)") ?? false;

  // One filter for both "By group" and "All puzzles", so it survives switching views.
  // Its settings (not the search) are remembered per hunt in this browser.
  const [filter, setFilter] = useState<PuzzleFilter>(() => loadFilter(uid));
  // Each list's sort, remembered per hunt and view in this browser.
  const [boardSort, setBoardSort] = useState<PuzzleSort>(() => loadSort(uid, "board"));
  const [allSort, setAllSort] = useState<PuzzleSort>(() => loadSort(uid, "all"));
  // The route param can change without remounting (hunt to hunt), so reload then.
  useEffect(() => {
    setFilter(loadFilter(uid));
    setBoardSort(loadSort(uid, "board"));
    setAllSort(loadSort(uid, "all"));
    setCollapse(loadCollapse(uid));
    setSearchOpen(null);
    const view = loadView(uid);
    setVisitedViews(new Set([view]));
    setSelectedView(view);
    setRenderedView(view);
  }, [uid]);

  const switchView = useCallback((next: BoardView) => {
    setSelectedView(next);
    saveView(uid, next);
    startTransition(() => {
      setRenderedView(next);
      setVisitedViews((prev) => (prev.has(next) ? prev : new Set(prev).add(next)));
    });
  }, [uid]);

  // Saved here, in the setter, not in an effect on `filter`: an effect would
  // write the previous hunt's filter under the new hunt's key on a switch.
  const updateFilter = useCallback(
    (next: PuzzleFilter) => {
      setFilter(next);
      saveFilter(uid, next);
    },
    [uid],
  );
  // A changed search re-opens every group that still has matches.
  const changeFilter = useCallback(
    (next: PuzzleFilter) => {
      updateFilter(next);
      setSearchOpen(null);
    },
    [updateFilter],
  );
  // Saved in the setter, like the filter (see updateFilter).
  const changeBoardSort = useCallback(
    (next: PuzzleSort) => {
      setBoardSort(next);
      saveSort(uid, "board", next);
    },
    [uid],
  );
  const changeAllSort = useCallback(
    (next: PuzzleSort) => {
      setAllSort(next);
      saveSort(uid, "all", next);
    },
    [uid],
  );
  // Saved in the setter, like the filter (see updateFilter).
  const updateCollapse = useCallback(
    (next: CollapseOverrides) => {
      setCollapse(next);
      saveCollapse(uid, next);
    },
    [uid],
  );

  // A flat, de-duplicated puzzle list for the "All puzzles" table.
  const allPuzzles = useMemo(() => {
    if (!rawData) return [];
    const seen = new Map<number, (typeof rawData.board)[number]["puzzles"][number]>();
    rawData.board.forEach((g) => g.puzzles.forEach((p) => seen.set(p.id, p)));
    return Array.from(seen.values());
  }, [rawData]);
  // Minis have no board row; their own images are checked for image-only links.
  const miniImageIds = useMemo(
    () => allPuzzles.flatMap((p) => p.mini_puzzles.flatMap((m) => m.image_media_ids ?? [])),
    [allPuzzles],
  );

  // Apply the Admin "view as" ceiling: overriding can_manage/can_administer here
  // cascades to every gated child, since they all read detail.hunt.{can_manage,can_administer}.
  const data = useMemo(
    () => (rawData ? applyViewAs(rawData, viewAs) : null),
    [rawData, viewAs],
  );

  // The mini badge numbers, once for every view (By group's columns and the All table).
  const badges = useMemo(() => (data ? miniBadges(data.board) : new Map() as MiniBadges), [data]);

  // The chat dialog is mounted only while in use; useLingering keeps its fade.
  const chat = useLingering(
    chatPuzzleId != null ? allPuzzles.find((p) => p.id === chatPuzzleId) ?? null : null,
  );

  // The address the board itself last wrote (see the drawer effect below). It is
  // never a deep link: that's what stops a closing drawer's stale ?puzzle= from
  // reopening it. This effect must stay ABOVE the drawer effect, so in the render
  // that closes a drawer it still compares against the old address.
  const boardAddress = useRef("");

  // Handle a deep link once, as soon as the board has loaded; it leaves only the
  // drawer's ?puzzle= in the address.
  useEffect(() => {
    if (!rawData || searchParams.size === 0) return;
    if (isOwnAddress(searchParams.toString(), boardAddress.current)) return;
    const link = parseBoardLink(searchParams.toString());
    const archived = rawData.hunt.archived;
    // Children included: ?puzzle=<child id> opens the child's drawer.
    const r = link.puzzleId != null
      ? resolveDeepLink(link, allPuzzles.flatMap((p) => [p, ...p.mini_puzzles]), []) : null;
    const imageOnly = r == null ? link.mediaId : r.puzzleId == null ? r.mediaId : null;
    // An image-only link is checked against the hunt's evidence: wait for it.
    // If the evidence query failed, open the image anyway rather than block.
    if (imageOnly != null && !archived && evidencePending) return;
    if (r != null) {
      if (r.puzzleId == null) {
        // Unknown puzzle: say so, but still open the image on its own.
        notifications.show({ message: r.notice ?? "", color: "yellow" });
      } else {
        // The strip resolves the image itself (it owns the image lists).
        setNotesPuzzleId(r.puzzleId);
        setDeepMediaId(link.mediaId);
      }
    }
    if (imageOnly != null) {
      if (archived) notifications.show({ message: ARCHIVED_NOTICE, color: "yellow" });
      else if (evidence && !imageOnlyLinkLive(imageOnly, evidence, miniImageIds)) {
        // "That puzzle no longer exists" already covers its image.
        if (r == null) notifications.show({ message: IMAGE_GONE_NOTICE, color: "yellow" });
      } else setBoardMediaId(imageOnly);
    }
    boardAddress.current = r?.puzzleId != null ? `puzzle=${r.puzzleId}` : "";
    setSearchParams(new URLSearchParams(boardAddress.current), { replace: true });
  }, [rawData, allPuzzles, miniImageIds, searchParams, setSearchParams, evidence, evidencePending]);

  // The address follows the drawer: ?puzzle=<id> while one is open, bare when
  // none is, so the chat extension can show that puzzle's chat. Replaced, not
  // pushed (Back doesn't step through drawers). Only on a change of drawer, so
  // a deep link arriving before the board loads isn't cleared before it's read.
  const shownDrawer = useRef<number | null>(null);
  useEffect(() => {
    if (shownDrawer.current === notesPuzzleId) return;
    shownDrawer.current = notesPuzzleId;
    setSearchParams((cur) => {
      const next = drawerSearch(cur.toString(), notesPuzzleId);
      if (next === null) return cur;
      boardAddress.current = next;
      return new URLSearchParams(next);
    }, { replace: true });
  }, [notesPuzzleId, setSearchParams]);

  // A board link the extension folded in from a duplicate tab arrives as a message: apply
  // it as this tab's query, without reloading, and the deep-link effect above handles it.
  // The attribute tells the extension this board can take one (else it navigates the tab).
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.puzzbotLinks = "1";
    const onMessage = (e: MessageEvent) => {
      const search = boardLinkFromMessage(e, window, window.location.origin);
      if (search) setSearchParams(new URLSearchParams(search));
    };
    window.addEventListener("message", onMessage);
    return () => {
      window.removeEventListener("message", onMessage);
      delete root.dataset.puzzbotLinks;
    };
  }, [setSearchParams]);

  const openNotes = useCallback((p: Puzzle) => setNotesPuzzleId(p.id), []);
  const openChat = useCallback((p: Puzzle) => setChatPuzzleId(p.id), []);
  const openSolve = useCallback((p: Puzzle) => setSolvePuzzleId(p.id), []);
  // Names Discord links in notes (puzzles, minis, the general channel).
  const channelNames = useMemo(
    () => (data ? channelNamesFromBoard(data.board, data.hunt) : null),
    [data],
  );

  if (isLoading) {
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );
  }
  if (error || !data) {
    return <Text c="red">Could not load this hunt (you may not have access).</Text>;
  }

  const views = boardViews({
    canManage: data.hunt.can_manage,
    canAdminister: data.hunt.can_administer,
    canvas: data.hunt.canvas_enabled,
    archived: data.hunt.archived,
  });
  // A view that is no longer offered (Canvas just switched off, say) falls back to the default.
  const activeControlView: BoardView = views.some((v) => v.value === selectedView) ? selectedView : DEFAULT_VIEW;
  const shown: BoardView = views.some((v) => v.value === renderedView) ? renderedView : DEFAULT_VIEW;
  // A child is not in allPuzzles (it has no board row): it is found under its parent.
  const notesParent = notesPuzzleId != null
    ? allPuzzles.find((p) => p.mini_puzzles.some((m) => m.id === notesPuzzleId)) ?? null : null;
  const notesPuzzle: Puzzle | null = notesPuzzleId != null
    ? allPuzzles.find((p) => p.id === notesPuzzleId)
      ?? notesParent?.mini_puzzles.find((m) => m.id === notesPuzzleId)
      ?? null
    : null;
  const solvePuzzle = solvePuzzleId != null ? allPuzzles.find((p) => p.id === solvePuzzleId) ?? null : null;
  const pct = data.summary.total ? Math.round((data.summary.solved / data.summary.total) * 100) : 0;

  return (
    <ChannelNamesContext.Provider value={channelNames}>
    <Stack gap="md">
      <ExtensionUpdateNotice />
      <Group justify="space-between" align="center">
        <div>
          <Group gap="sm" style={{ rowGap: 2 }}>
            <Anchor component={Link} to="/" size="sm">
              <Group gap={4} wrap="nowrap">
                <IconArrowLeft size={14} /> All hunts
              </Group>
            </Anchor>
            <Title order={3}>
              <Anchor href={data.hunt.url} target="_blank" inherit underline="hover">
                {data.hunt.name}
              </Anchor>
            </Title>
            {data.hunt.team_name && <Text c="dimmed">{data.hunt.team_name}</Text>}
            {data.hunt.archived && <Badge color="gray">Archived</Badge>}
            {completeLabel(data.hunt.multi_team) && (
              // Not upper-cased like other badges: "1ST OF 5" reads oddly.
              <Badge color="green" variant="light" tt="none">{completeLabel(data.hunt.multi_team)}</Badge>
            )}
            {/* Not on a phone, where the title's row has no room for it (user, 2026-12-24). */}
            {!isNarrow && data.hunt.voice_url && huntVoiceCount(data.hunt.uid, data.hunt.voice_count, voice) > 0 && (
              <Anchor href={data.hunt.voice_url} target="_blank" rel="noreferrer" aria-label="Join hunt voice">
                <VoiceBadge count={huntVoiceCount(data.hunt.uid, data.hunt.voice_count, voice)} />
              </Anchor>
            )}
          </Group>
        </div>
        {/* A phone has the count as text on the hunt info's last line, and no bar. */}
        {!isNarrow && (
          <Stack gap={4} w={220}>
            <Text size="sm" ta="right">
              {data.summary.solved}/{data.summary.total} solved
            </Text>
            <Progress value={pct} color="green" />
          </Stack>
        )}
      </Group>

      {/* Hunt info — visible to all users who can see the hunt */}
      <HuntInfoPanel
        uid={uid!}
        editable={!data.hunt.archived}
        canManage={data.hunt.can_manage}
        url={data.hunt.url}
        start_timestamp={data.hunt.start_timestamp}
        end_timestamp={data.hunt.end_timestamp}
        sheet_url={data.hunt.sheet_url}
        solved_sheet_url={data.hunt.solved_sheet_url}
        matching_sheet_url={data.hunt.matching_sheet_url}
        sheet_mode={data.hunt.sheet_mode}
        drive_folder_url={data.hunt.drive_folder_url}
        hunt_sheets={data.hunt_sheets}
        username={data.hunt.username}
        password={data.hunt.password}
        compact={isNarrow}
        solvedText={`${data.summary.solved}/${data.summary.total} solved`}
      />

      <Group justify="space-between" align="center">
        {/* Wide screens: the tab bar. Narrow ones get a dropdown, since the bar
            needs up to 660px and cannot scroll. */}
        <SegmentedControl
          className="hunt-view-tabs"
          data-pending={isPending ? "true" : undefined}
          visibleFrom="md"
          value={activeControlView}
          onChange={(v) => switchView(v as BoardView)}
          data={views.map(({ label, value }) => ({ label, value }))}
          w={views.reduce((sum, v) => sum + v.width, 0)}
        />
        <Select
          hiddenFrom="md"
          aria-label="View"
          value={activeControlView}
          onChange={(v) => v && switchView(v as BoardView)}
          data={views.map(({ label, value }) => ({ label, value }))}
          allowDeselect={false}
          w={180}
        />
        <Group gap="sm">
          {/* Every hunt: in a tabs hunt it closes solved puzzles' pages, and the extension
              never closes a shared spreadsheet (user, 2026-12-09). */}
          {extensionSupports("closeSolved") && (
            <Button variant="light" color="gray" leftSection={<IconBrowserX size={16} />} onClick={() => closeSolved()}>
              Close solved tabs
            </Button>
          )}
          {!data.hunt.archived && <CreateControls detail={data} uid={uid!} merged={belowTabs} />}
        </Group>
      </Group>

      <Box style={{ opacity: isPending ? 0.65 : 1, transition: "opacity 120ms ease" }}>
        {(visitedViews.has("board") || shown === "board") && (
          <Box style={{ display: shown === "board" ? undefined : "none" }}>
            <BoardByGroupView
              data={data}
              badges={badges}
              allPuzzles={allPuzzles}
              filter={filter}
              onChangeFilter={changeFilter}
              sort={boardSort}
              onSortChange={changeBoardSort}
              collapse={collapse}
              onCollapseChange={updateCollapse}
              searchOpen={searchOpen}
              onSearchOpenChange={setSearchOpen}
              live={live}
              voice={voice}
              presence={presence}
              isNarrow={isNarrow}
              onSolve={openSolve}
              onOpenNotes={openNotes}
              onOpenChat={openChat}
            />
          </Box>
        )}
        {(visitedViews.has("all") || shown === "all") && (
          <Box style={{ display: shown === "all" ? undefined : "none" }}>
            <PuzzleTable
              detail={data}
              badges={badges}
              puzzles={allPuzzles}
              live={live}
              voice={voice}
              presence={presence}
              onSolve={openSolve}
              onOpenNotes={openNotes}
              onOpenChat={openChat}
              filter={filter}
              onFilterChange={updateFilter}
              sort={allSort}
              onSortChange={changeAllSort}
            />
          </Box>
        )}
        {data.hunt.can_manage && (visitedViews.has("arrange") || shown === "arrange") && (
          <Box style={{ display: shown === "arrange" ? undefined : "none" }}>
            <DragBoard detail={data} uid={uid!} isNarrow={isNarrow} />
          </Box>
        )}
        {shown === "matching" && (
          <MatchingPanel detail={data} uid={uid!} layout={isNarrow ? "phone" : "desktop"} />
        )}
        {shown === "evidence" && <EvidencePanel uid={uid!} detail={data} />}
        {shown === "canvas" && <CanvasPanel uid={uid!} detail={data} />}
        {shown === "manage" && (data.hunt.can_manage || data.hunt.can_administer) && (() => {
          // Organiser-level pieces (hidden on archived hunts, where can_manage is false).
          const canvasControl = data.hunt.can_manage && (
            <CanvasTogglePanel uid={uid!} enabled={data.hunt.canvas_enabled} />
          );
          const maintenance = data.hunt.can_manage && (
            <>
              <UnregisteredTabsPanel uid={uid!} puzzles={allPuzzles} />
              <ReconcilePanel uid={uid!} />
              {/* The media sweep is a bulk delete, so organiser-gated too. */}
              <MediaSweepPanel uid={uid!} />
            </>
          );
          return (
            <Stack gap="md" maw={760}>
              {data.hunt.can_administer ? (
                // Admin: every section; reachable even when archived (to unarchive).
                <AdminSettingsPanel
                  uid={uid!}
                  huntName={data.hunt.name}
                  url={data.hunt.url}
                  start_timestamp={data.hunt.start_timestamp}
                  end_timestamp={data.hunt.end_timestamp}
                  username={data.hunt.username}
                  password={data.hunt.password}
                  teamName={data.hunt.team_name}
                  url_sep={data.hunt.url_sep}
                  puzzle_prefix={data.hunt.puzzle_prefix}
                  archived={data.hunt.archived}
                  isTeamHunt={data.hunt.is_team_hunt}
                  multiTeam={data.hunt.multi_team}
                  hasSolvedSheet={!!data.hunt.solved_sheet_url}
                  sheetMode={data.hunt.sheet_mode}
                  puzzleCount={data.summary.total}
                  voicePerPuzzle={data.hunt.voice_per_puzzle}
                  sharedUnassignedSheet={data.hunt.shared_unassigned_sheet !== false}
                  headerStyle={data.hunt.header_style}
                  canvasControl={canvasControl}
                  maintenance={maintenance}
                  teamRole={
                    // Hidden on archived (read-only) hunts.
                    !data.hunt.archived && (
                      <GateHuntPanel uid={uid!} isGated={data.hunt.is_gated} roleName={data.hunt.role_name} />
                    )
                  }
                />
              ) : (
                // Organiser without admin: only the organiser-level sections.
                <>
                  <ManageSection title="Advanced" collapsible>{canvasControl}</ManageSection>
                  <ManageSection title="Maintenance">{maintenance}</ManageSection>
                </>
              )}
            </Stack>
          );
        })()}
      </Box>

      <PresenceClaim channelId={notesPuzzle?.channel_id ?? null} />
      <PuzzleDrawer puzzle={notesPuzzle} parent={notesParent} onOpenPuzzle={setNotesPuzzleId} detail={data} voice={voice} onClose={() => { setNotesPuzzleId(null); setDeepMediaId(null); }}
        openMediaId={deepMediaId}
        onMediaOpened={() => setDeepMediaId(null)}
      />
      <MarkupModal mediaId={boardMediaId} alt={data.hunt.name} onClose={() => setBoardMediaId(null)} />
      <SolveModal
        puzzle={solvePuzzle}
        uid={data.hunt.uid}
        onClose={() => setSolvePuzzleId(null)}
        onReopen={(id) => {
          if (!allPuzzles.some((p) => p.id === id)) return false;
          setSolvePuzzleId(id);
          return true;
        }}
      />
      {chat.value && (
        <ChatViewer
          opened={chat.opened}
          onClose={() => setChatPuzzleId(null)}
          channelId={chat.value.channel_id}
          live={!data.hunt.archived}
          title={chat.value.name}
          discordDeepUrl={chat.value.discord_deep_url}
          discordUrl={chat.value.discord_url}
        />
      )}
    </Stack>
    </ChannelNamesContext.Provider>
  );
}
