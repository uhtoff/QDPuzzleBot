import { ActionIcon, Badge, Button, Chip, Drawer, Group, Loader, Menu, ScrollArea, SegmentedControl, Stack, Table, Text, TextInput, UnstyledButton } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  feedsNothingRequest, placeAnswerRequest, retagRequest, useSetExpectedFeedingAnswers,
} from "../api";
import { PendingQueue, refetchFresh, watchFreshData } from "../lib/pendingQueue";
import {
  allMatchRows, applyPending, buildRows, checkExpectedInput, expectEditAction, formatExpected, formatNeed, groupCount, huntTotals, inverseOps,
  isOnMeta, isOverfill, listedMetas, metaKind, opFor, overfillPrompt, panelPuzzles, reconcileSelection, removeOps, retagParams,
  canAlsoFeed, canUnassign, DEFAULT_SCOPE, inverseGroupOps, memberCount, plainGroups, scopeFor, selectionHint, tapResult,
  type MatchRow, type OpTarget, type PendingOp, type RowFilter, type RowScope, type Selection, type Tap,
} from "../lib/matching";
import type { BoardGroup, HuntDetail } from "../types";
import { notifyError } from "../util";
import { AddToGroupPicker } from "./AddToGroupPicker";
import { KINDS, PLAIN_GROUP, kindAccentVar } from "./MetaBadge";
import { ConfirmModal } from "./ConfirmModal";
import { rowActivate } from "../lib/rowActivate";
import { usePinnedRows } from "../lib/usePinnedRows";
import { UndoToasts } from "../lib/undoToasts";
import { DIVIDER, FILL_BANNER_BG, FILL_BANNER_BORDER, ROW_LINE, rowBg } from "../lib/matchingColours";

type SortCol = "puzzle" | "answer" | "len";

interface PendingConfirm {
  title: string;
  message: string;
  run: () => void;
  confirmLabel?: string;
  confirmColor?: string;
}

const NONE: Selection = { kind: "none" };

function describeOp(op: PendingOp): string {
  switch (op.kind) {
    case "place": return "place the answer";
    case "clearAnswer": return "unassign the answer";
    case "feedsNothing": return op.on ? "mark as feeding nothing" : "clear feeding nothing";
    case "retag": return op.plain ? "update the puzzle's group" : "update the puzzle's meta";
  }
}

function send(op: PendingOp): Promise<{ warning?: string }> {
  switch (op.kind) {
    case "place":
      return placeAnswerRequest({ puzzleId: op.puzzleId, answerId: op.answerId, groupCode: op.groupCode, mode: op.mode });
    case "clearAnswer":
      return placeAnswerRequest({ puzzleId: op.puzzleId, answerId: op.answerId, mode: "clear" });
    case "feedsNothing":
      return feedsNothingRequest({ puzzleId: op.puzzleId, answerId: op.answerId, on: op.on });
    case "retag":
      return retagRequest(retagParams(op));
  }
}

/** Pane height: the viewport less the page chrome above the panel, never under 360px. */
const PANE_H = "max(360px, calc(100vh - 300px))";
const LONG_PRESS_MS = 500;

// Row colours are lib/matchingColours.ts (rowBg). "remove" there is a meta the selected row
// is already on (or, meta first, a row already on the meta): a tap takes it off, after
// asking (user, 2026-12-09).

/** One queue per hunt, outliving the panel: closing the slide-out or switching views mid-burst
 *  must not orphan a queue that is still sending (a second one would break "the server never
 *  sees two at once") or lose the optimistic overlay. The panel subscribes while mounted. */
const queues = new Map<string, { queue: PendingQueue; listeners: Set<(ops: PendingOp[]) => void> }>();

/** Undo toasts outlive the panel (like the queue), so they are kept per hunt. */
const undoRegistries = new Map<string, UndoToasts>();
function undoToastsFor(uid: string): UndoToasts {
  let r = undoRegistries.get(uid);
  if (!r) {
    r = new UndoToasts();
    undoRegistries.set(uid, r);
  }
  return r;
}

function queueFor(uid: string, qc: QueryClient) {
  let entry = queues.get(uid);
  if (!entry) {
    const listeners = new Set<(ops: PendingOp[]) => void>();
    const queue = new PendingQueue({
      send,
      refetch: () => refetchFresh(qc, ["hunt", uid]),
      onChange: (ops) => listeners.forEach((l) => l(ops)),
      onError: (op, message) =>
        notifications.show({ color: "red", message: `Couldn't ${describeOp(op)}: ${message}` }),
      onWarning: (message) => notifications.show({ color: "yellow", message, autoClose: 8000 }),
    });
    // A change whose reload failed keeps its overlay until fresh data does land (the poll).
    watchFreshData(qc, ["hunt", uid], () => queue.dataRefreshed());
    entry = { queue, listeners };
    queues.set(uid, entry);
  }
  return entry;
}

/** `text` cut to `max` characters with an ellipsis, for one-line toasts. */
function shorten(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

interface PanelProps {
  detail: HuntDetail;
  uid: string;
  layout: "desktop" | "phone";
  /** The Show control, when the parent counts by it too (the Matching button). */
  show?: [RowScope, (s: RowScope) => void];
}

/** Keyed on the hunt, so selection, filter and queue never carry across hunts. */
export function MatchingPanel(props: PanelProps) {
  return <MatchingPanelInner key={props.uid} {...props} />;
}

function MatchingPanelInner({ detail, uid, layout, show }: PanelProps) {
  const phone = layout === "phone";
  const board = detail.board;
  const qc = useQueryClient();
  const setExpected = useSetExpectedFeedingAnswers(uid);

  const { queue, listeners } = queueFor(uid, qc);
  const [ops, setOps] = useState<PendingOp[]>(() => queue.ops);
  useEffect(() => {
    listeners.add(setOps);
    setOps(queue.ops);
    return () => { listeners.delete(setOps); };
  }, [queue, listeners]);

  const [sel, setSel] = useState<Selection>(NONE);
  const [filter, setFilter] = useState<RowFilter>({ kind: "unassigned" });
  const [find, setFind] = useState("");
  const ownShow = useState<RowScope>(DEFAULT_SCOPE);
  const [scope, setScope] = show ?? ownShow;
  const listScope = scopeFor(filter, scope);
  const [sort, setSort] = useState<{ col: SortCol; dir: "asc" | "desc" }>({ col: "puzzle", dir: "asc" });
  const [unsolvedOpen, setUnsolvedOpen] = useState(true);
  const [confirm, setConfirm] = useState<PendingConfirm | null>(null);
  const [pick, setPick] = useState<MatchRow | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [tab, setTab] = useState<"answers" | "metas">("answers");
  const [sheetOpen, setSheetOpen] = useState(false);
  const [menuFor, setMenuFor] = useState<string | null>(null);
  const pressTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const undoToasts = undoToastsFor(uid);
  const longPressed = useRef(false);

  const serverPuzzles = useMemo(() => panelPuzzles(board), [board]);
  const display = useMemo(() => applyPending(serverPuzzles, board, ops), [serverPuzzles, board, ops]);
  const metas = useMemo(() => listedMetas(board, display), [board, display]);
  const groups = useMemo(() => plainGroups(board), [board]);
  // The Unassigned number follows Show, so metas can be left out of it (user, 2026-12-27).
  const totals = useMemo(() => huntTotals(board, display, scope), [board, display, scope]);
  const allRows = useMemo(() => allMatchRows(display, board), [display, board]);
  const { keys: pinned, viewport } = usePinnedRows(sel.kind === "fill" ? sel.groupId : null,
    (id) => allRows.filter((r) => isOnMeta(r, id)).map((r) => r.key));
  const { answers, unsolved } = useMemo(
    () => buildRows(display, { filter, find, sort, board, scope: listScope, pinned }),
    [display, filter, find, sort, board, listScope, pinned],
  );
  const feedsNothingCount = allRows.filter((r) => r.state === "excluded").length;

  // Another user's change arrived and the selected row / filled meta is gone.
  useEffect(() => {
    const keys = new Set(allRows.map((r) => r.key));
    const ids = new Set([...metas, ...groups].map((g) => g.tag_group_id));
    setSel((prev) => reconcileSelection(prev, keys, ids));
  }, [allRows, metas, groups]);

  const apply = (tap: Tap): { sel: Selection; ops: PendingOp[] } => {
    const result = tapResult(sel, tap, display, board);
    setSel(result.sel);
    return result;
  };

  useEffect(() => {
    if (sel.kind === "none") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSel(NONE);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sel]);

  const selectedRow = sel.kind === "row" ? allRows.find((r) => r.key === sel.key) ?? null : null;
  const metaById = (id: number) => [...metas, ...groups].find((g) => g.tag_group_id === id) ?? null;
  const isPlain = (g: BoardGroup) => groups.includes(g);
  const fillMeta = sel.kind === "fill" ? metaById(sel.groupId) : null;

  const labelOf = (row: MatchRow) => row.answer ?? row.puzzleName;

  function showUndo(row: MatchRow, newOps: PendingOp[], targetName: string, movedOnMeta: boolean,
                    groupInverse?: PendingOp[] | null) {
    const inverse = groupInverse !== undefined ? groupInverse
      : inverseOps(row, display, applyPending(display, board, newOps), board);
    const puzzle = display.find((p) => p.id === row.puzzleId);
    const channelStays =
      movedOnMeta && row.answerId !== null && row.metaIds.length > 0 && !!puzzle &&
      puzzle.solved && puzzle.answers.length >= puzzle.expected_answers;
    const id = `matching-undo-${Date.now()}-${Math.random()}`;
    let undone = false;
    // An older toast for this answer would undo to a state before this move.
    const subject = { puzzleId: row.puzzleId, answerId: row.answerId };
    undoToasts.supersede(subject).forEach((old) => notifications.hide(old));
    const label = shorten(labelOf(row), 40);
    const text = `${label} → ${targetName}`;
    const message: ReactNode = inverse ? (
      <Group gap="xs" wrap="nowrap" align="center">
        <Text size="sm" style={{ flex: 1, minWidth: 0 }}>{text}</Text>
        <Button
          size="compact-xs"
          variant="light"
          style={{ flexShrink: 0 }}
          onClick={() => {
            if (undone) return;
            undone = true;
            undoToasts.remove(id);
            inverse.forEach((o) => queue.enqueue(o));
            notifications.hide(id);
            // Undo puts the answer back, but a channel the move relocated is
            // not moved back (user, 2026-11-29) — say so only now.
            if (channelStays) {
              notifications.show({
                message: `${label} is back. Its channel stays where it is now.`,
                autoClose: 6000,
              });
            }
          }}
        >
          Undo
        </Button>
      </Group>
    ) : text;
    if (inverse) undoToasts.add(id, subject, () => { undone = true; });
    notifications.show({ id, message, autoClose: 6000, onClose: () => undoToasts.remove(id) });
  }

  /** Enqueue a tap's ops, asking first when it over-fills a meta. */
  function commit(row: MatchRow, newOps: PendingOp[], meta: BoardGroup | null, targetName: string) {
    if (newOps.length === 0) return;
    const run = () => {
      newOps.forEach((o) => queue.enqueue(o));
      showUndo(row, newOps, targetName, meta !== null);
    };
    if (meta) {
      const before = groupCount(meta, display);
      const after = groupCount(meta, applyPending(display, board, newOps));
      if (isOverfill(before, after)) {
        const prompt = overfillPrompt(meta, before, labelOf(row));
        setConfirm({ title: prompt.title, message: prompt.message, run });
        return;
      }
    }
    run();
  }

  /** Enqueue a tap that puts the row's whole puzzle in a plain group: no count to over-fill,
   *  and every answer of the puzzle comes too, so the toast names the puzzle. */
  function commitGroup(row: MatchRow, newOps: PendingOp[], g: BoardGroup) {
    if (newOps.length === 0) return;
    newOps.forEach((o) => queue.enqueue(o));
    showUndo({ ...row, answer: null, answerId: null }, newOps, g.name, false,
      inverseGroupOps(row, g.tag_group_id, g.group_code ?? "", board));
  }

  /** A tap on a meta the row is already on: ask, then take it off (an answer is unplaced, an
   *  unsolved puzzle untagged; the puzzle leaves once none of its answers is there). */
  function askRemove(row: MatchRow, g: BoardGroup) {
    const newOps = removeOps(row, g.tag_group_id, g.group_code ?? "");
    if (newOps.length === 0) return;
    const label = isPlain(g) ? row.puzzleName : labelOf(row);
    setConfirm({
      title: isPlain(g) ? "Remove from group?" : "Remove from meta?",
      message: `Remove ${label} from ${g.name}?`,
      confirmLabel: "Remove",
      confirmColor: "red",
      run: () => {
        newOps.forEach((o) => queue.enqueue(o));
        notifications.show({ message: `${shorten(label, 40)} removed from ${g.name}`, autoClose: 6000 });
      },
    });
  }

  function tapRow(row: MatchRow) {
    if (longPressed.current) {
      longPressed.current = false;
      return;
    }
    if (fillMeta && isOnMeta(row, fillMeta.tag_group_id)) {
      askRemove(row, fillMeta); // meta first: the meta stays selected for the next row
      return;
    }
    const { ops: newOps, sel: next } = apply({ kind: "row", row });
    if (fillMeta && isPlain(fillMeta)) commitGroup(row, newOps, fillMeta);
    else if (sel.kind === "fill") commit(row, newOps, fillMeta, fillMeta?.name ?? "");
    else if (phone && next.kind === "row") setSheetOpen(true);
  }

  function tapMeta(g: BoardGroup) {
    const row = selectedRow;
    if (row && isOnMeta(row, g.tag_group_id)) {
      setSel(NONE);
      setSheetOpen(false);
      askRemove(row, g);
      return;
    }
    const { ops: newOps, sel: next } = apply({
      kind: isPlain(g) ? "group" : "meta", groupId: g.tag_group_id, groupCode: g.group_code ?? "",
    });
    if (row && isPlain(g)) commitGroup(row, newOps, g);
    else if (row) commit(row, newOps, g, g.name);
    setSheetOpen(false);
    if (phone && !row && next.kind === "fill") setTab("answers");
  }

  function tapSpecial(target: Extract<OpTarget, { kind: "feedsNothing" | "unassign" }>) {
    const row = selectedRow;
    const { ops: newOps } = apply({ kind: "target", target });
    if (row) commit(row, newOps, null, target.kind === "feedsNothing" ? "Feeds nothing" : "Unassigned");
    setSheetOpen(false);
  }

  const cancelPress = () => {
    if (pressTimer.current) clearTimeout(pressTimer.current);
    pressTimer.current = null;
  };
  const startPress = (key: string) => {
    cancelPress();
    longPressed.current = false; // a stale flag from a press that fired no click must not eat this tap
    pressTimer.current = setTimeout(() => {
      longPressed.current = true;
      setMenuFor(key);
    }, LONG_PRESS_MS);
  };
  useEffect(() => cancelPress, []);

  function alsoFeeds(row: MatchRow, g: BoardGroup) {
    const target: OpTarget = { kind: "meta", groupId: g.tag_group_id, groupCode: g.group_code ?? "" };
    const newOps = row.answerId !== null
      ? opFor({ ...row, metaIds: [] }, target, display) // always "add"
      : [{ kind: "retag", puzzleId: row.puzzleId, groupId: g.tag_group_id, groupCode: g.group_code ?? "", mode: "add" } as PendingOp];
    commit(row, newOps, g, g.name);
  }

  function saveExpected(g: BoardGroup, text: string) {
    setEditing(null);
    if (expectEditAction(g, display, text) === "none") return;
    const parsed = checkExpectedInput(g, display, text);
    if (!parsed.ok) {
      notifications.show({ color: "red", message: parsed.message });
      return;
    }
    setExpected.mutate({ tagGroupId: g.tag_group_id, count: parsed.count, guess: parsed.guess }, { onError: notifyError });
  }

  const sortBy = (col: SortCol) =>
    setSort((s) => (s.col === col ? { col, dir: s.dir === "asc" ? "desc" : "asc" } : { col, dir: "asc" }));
  const arrow = (col: SortCol) => (sort.col === col ? (sort.dir === "asc" ? " ▲" : " ▼") : "");

  const pendingRow = (r: MatchRow) =>
    ops.some((o) => o.puzzleId === r.puzzleId && (!("answerId" in o) || o.answerId === null || o.answerId === r.answerId));

  const showsWhere = filter.kind === "all" || filter.kind === "meta";

  const renderRow = (r: MatchRow) => {
    const isSel = sel.kind === "row" && sel.key === r.key;
    // The metas it feeds, or failing those the plain groups it is in.
    const whereIds = r.metaIds.length > 0 ? r.metaIds : r.groupIds;
    const where = showsWhere && whereIds.length > 0
      ? whereIds.map((id) => board.find((g) => g.tag_group_id === id)?.name ?? "").filter(Boolean).join(", ")
      : null;
    const unsolvedRow = r.answerId === null;
    return (
      <Table.Tr
        key={r.key}
        data-testid={`row-${r.key}`}
        style={{ cursor: "pointer", background: rowBg(isSel ? "sel" : fillMeta ? (isOnMeta(r, fillMeta.tag_group_id) ? "remove" : "target") : null) }}
        onClick={() => tapRow(r)}
        {...rowActivate(() => tapRow(r))}
        aria-pressed={isSel}
        onContextMenu={canAlsoFeed(r) ? (e) => { e.preventDefault(); setMenuFor(r.key); } : undefined}
        onTouchStart={canAlsoFeed(r) ? () => startPress(r.key) : undefined}
        onTouchMove={cancelPress}
        onTouchEnd={cancelPress}
        onTouchCancel={cancelPress}
      >
        <Table.Td>
          <Group gap={6} wrap="nowrap">
            <div>
              <Group gap={6} wrap="nowrap">
                <Text size="sm" fw={unsolvedRow ? 600 : 400} lineClamp={1}>{r.puzzleName}</Text>
                {r.targetOf && (
                  <Badge size="xs" variant="light" color="grape" tt="none" style={{ flexShrink: 0 }} title={`Target of ${r.targetOf}`}>target</Badge>
                )}
              </Group>
              {where && <Text size="xs" c="dimmed">{`→ ${where}`}</Text>}
            </div>
            {pendingRow(r) && <Loader size={10} aria-label="Saving" />}
          </Group>
        </Table.Td>
        <Table.Td>
          {unsolvedRow
            ? <Text size="sm" c="dimmed">unsolved</Text>
            : <Text size="sm" ff="monospace" fw={600}>{r.answer}</Text>}
        </Table.Td>
        <Table.Td ta="right">{r.length ?? ""}</Table.Td>
        <Table.Td w={32} onClick={(e) => e.stopPropagation()}>
          {canAlsoFeed(r) && <Menu position="bottom-end" withinPortal opened={menuFor === r.key} onChange={(o) => setMenuFor(o ? r.key : null)}>
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" size="sm" aria-label={`Actions for ${labelOf(r)}`}>⋯</ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => { setMenuFor(null); setPick(r); }}>Also feeds…</Menu.Item>
            </Menu.Dropdown>
          </Menu>}
        </Table.Td>
      </Table.Tr>
    );
  };

  const targeting = selectedRow !== null;
  const hint = selectedRow
    ? selectionHint(selectedRow, labelOf(selectedRow))
    : fillMeta ? "" : groups.length > 0 ? "Tap an answer, then a meta or group" : "Tap an answer, then a meta";

  const filterChips = (
    <Group gap={6}>
      {([["unassigned", "Unassigned"], ["all", "All"], ["feedsNothing", "Feeds nothing"]] as const).map(([kind, label]) => (
        <Chip key={kind} size="xs" checked={filter.kind === kind} onChange={() => setFilter({ kind })}>{label}</Chip>
      ))}
      {filter.kind === "meta" && (
        <Chip size="xs" checked onChange={() => setFilter({ kind: "unassigned" })}>
          {`${metaById(filter.groupId)?.name ?? "Meta"} ✕`}
        </Chip>
      )}
    </Group>
  );

  const answersPane = (
    <Stack gap="xs" style={{ flex: 1, minWidth: 0 }}>
      <Stack gap={6} px="xs" pt="xs">
        <TextInput size="xs" placeholder="Find a puzzle or answer" value={find} onChange={(e) => setFind(e.currentTarget.value)} />
        {filterChips}
        <Group gap="xs" wrap="nowrap">
          {/* No room for the word on a phone: the third choice would be cut off. */}
          {!phone && <Text size="xs" c="dimmed">Show</Text>}
          <SegmentedControl
            size="xs"
            aria-label="Which puzzles to show"
            value={listScope}
            disabled={listScope !== scope}
            onChange={(v) => setScope(v as RowScope)}
            data={[{ value: "others", label: "Non-target puzzles" }, { value: "targets", label: "Target puzzles" }, { value: "all", label: "All puzzles" }]}
          />
        </Group>
      </Stack>
      <ScrollArea h={PANE_H} viewportRef={viewport}>
        <Table highlightOnHover stickyHeader verticalSpacing={4}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th style={{ cursor: "pointer" }} onClick={() => sortBy("puzzle")}>{`Puzzle${arrow("puzzle")}`}</Table.Th>
              <Table.Th style={{ cursor: "pointer" }} onClick={() => sortBy("answer")}>{`Answer${arrow("answer")}`}</Table.Th>
              <Table.Th ta="right" style={{ cursor: "pointer" }} onClick={() => sortBy("len")}>{`Len${arrow("len")}`}</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {answers.map(renderRow)}
            {unsolved.length > 0 && (
              <Table.Tr style={{ cursor: "pointer" }} onClick={() => setUnsolvedOpen((o) => !o)}
                        {...rowActivate(() => setUnsolvedOpen((o) => !o))} aria-expanded={unsolvedOpen}>
                <Table.Td colSpan={4}>
                  <Text size="xs" c="dimmed">{`${unsolvedOpen ? "▾" : "▸"} Unsolved puzzles (${unsolved.length})`}</Text>
                </Table.Td>
              </Table.Tr>
            )}
            {unsolvedOpen && unsolved.map(renderRow)}
            {answers.length + unsolved.length === 0 && (
              <Table.Tr><Table.Td colSpan={4}><Text size="sm" c="dimmed">Nothing here.</Text></Table.Td></Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </ScrollArea>
    </Stack>
  );

  const metaTone = (g: BoardGroup): "sel" | "target" | "remove" | null =>
    sel.kind === "fill" && sel.groupId === g.tag_group_id ? "sel"
      : selectedRow && isOnMeta(selectedRow, g.tag_group_id) ? "remove"
        : targeting ? "target" : null;

  const metasPane = (
    <Stack gap="xs" style={{ flex: 1, minWidth: 0 }}>
      <ScrollArea h={PANE_H}>
        {/* Compact: the four columns must fit half the panel (a clipped Need
            column was the first thing seen on test). */}
        <Table highlightOnHover stickyHeader verticalSpacing={6} horizontalSpacing={6}
               style={{ whiteSpace: "nowrap" }}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Meta</Table.Th>
              <Table.Th ta="right">Assigned</Table.Th>
              <Table.Th ta="right">Expect</Table.Th>
              <Table.Th ta="right">Need</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {metas.map((g) => {
              const c = groupCount(g, display);
              const solved = g.target_solved;
              // The board's accent colour for the kind, so a row reads as the same thing as its card.
              const kind = KINDS[metaKind(g, display) ?? "meta"] ?? KINDS.meta;
              return (
                <Table.Tr
                  key={g.tag_group_id}
                  style={{ cursor: "pointer", background: rowBg(metaTone(g)) }}
                  onClick={() => tapMeta(g)}
                  {...rowActivate(() => tapMeta(g))}
                >
                  <Table.Td style={{ whiteSpace: "normal", borderLeft: `5px solid ${kindAccentVar(kind)}` }}>
                    <Text size="sm" c={solved ? "dimmed" : undefined}>
                      {g.name}
                      {solved && <> ✓ <Text span ff="monospace">{g.target_solution}</Text></>}
                    </Text>
                    {kind !== KINDS.meta && <Text size="xs" c="dimmed">{kind.label.toLowerCase()}</Text>}
                  </Table.Td>
                  <Table.Td ta="right">
                    <UnstyledButton
                      title="Show these"
                      onClick={(e) => {
                        if (sel.kind !== "none") return; // mid-selection the number is just part of the meta row
                        e.stopPropagation();
                        setFilter({ kind: "meta", groupId: g.tag_group_id });
                      }}
                      style={{ textDecoration: "underline dotted" }}
                    >
                      {c.assigned}
                    </UnstyledButton>
                    {c.pending > 0 && <Text span size="xs" c="dimmed">{` +${c.pending}`}</Text>}
                  </Table.Td>
                  <Table.Td ta="right" onClick={(e) => e.stopPropagation()}>
                    {editing === g.tag_group_id ? (
                      <ExpectInput
                        initial={c.expected == null ? "" : formatExpected(c)}
                        onSave={(text) => saveExpected(g, text)}
                        onCancel={() => setEditing(null)}
                      />
                    ) : (
                      <UnstyledButton title="Edit" onClick={() => setEditing(g.tag_group_id)} style={{ borderBottom: "1px dashed var(--mantine-color-gray-5)" }}>
                        {formatExpected(c)}
                      </UnstyledButton>
                    )}
                  </Table.Td>
                  <Table.Td ta="right" style={{ whiteSpace: "nowrap" }}>
                    <Text size="sm" span c={c.need != null && c.need < 0 ? "orange.8" : c.need === 0 ? "green.8" : undefined} fw={c.need != null && c.need < 0 ? 600 : undefined}>
                      {formatNeed(c)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              );
            })}
            {groups.length > 0 && (
              <Table.Tr>
                <Table.Td><Text size="xs" c="dimmed">Groups with no meta</Text></Table.Td>
                <Table.Td ta="right"><Text size="xs" c="dimmed">Puzzles</Text></Table.Td>
                <Table.Td /><Table.Td />
              </Table.Tr>
            )}
            {groups.map((g) => (
              <Table.Tr
                key={g.tag_group_id}
                style={{ cursor: "pointer", background: rowBg(metaTone(g)) }}
                onClick={() => tapMeta(g)}
                {...rowActivate(() => tapMeta(g))}
              >
                <Table.Td style={{ whiteSpace: "normal", borderLeft: `5px solid ${kindAccentVar(PLAIN_GROUP)}` }}>
                  <Text size="sm">{g.name}</Text>
                </Table.Td>
                <Table.Td ta="right">
                  <UnstyledButton
                    title="Show these"
                    onClick={(e) => {
                      if (sel.kind !== "none") return;
                      e.stopPropagation();
                      setFilter({ kind: "meta", groupId: g.tag_group_id });
                    }}
                    style={{ textDecoration: "underline dotted" }}
                  >
                    {memberCount(g, display)}
                  </UnstyledButton>
                </Table.Td>
                <Table.Td /><Table.Td />
              </Table.Tr>
            ))}
            <Table.Tr style={{ cursor: "pointer", background: targeting ? rowBg("target") : undefined }} onClick={() => tapSpecial({ kind: "feedsNothing" })}
                      {...rowActivate(() => tapSpecial({ kind: "feedsNothing" }))}>
              <Table.Td style={{ whiteSpace: "normal" }}><Text size="sm" fs="italic">Feeds nothing</Text></Table.Td>
              <Table.Td ta="right">
                <UnstyledButton
                  title="Show these"
                  onClick={(e) => {
                    if (sel.kind !== "none") return;
                    e.stopPropagation();
                    setFilter({ kind: "feedsNothing" });
                  }}
                  style={{ textDecoration: "underline dotted" }}
                >
                  {feedsNothingCount}
                </UnstyledButton>
              </Table.Td>
              <Table.Td /><Table.Td />
            </Table.Tr>
            {selectedRow && canUnassign(selectedRow) && (
              <Table.Tr style={{ cursor: "pointer", background: rowBg("target") }} onClick={() => tapSpecial({ kind: "unassign" })}
                        {...rowActivate(() => tapSpecial({ kind: "unassign" }))}>
                <Table.Td colSpan={4}><Text size="sm" fs="italic">Back to unassigned</Text></Table.Td>
              </Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </ScrollArea>
    </Stack>
  );

  const pickItems = pick
    ? metas.filter((g) => g.group_code && !pick.metaIds.includes(g.tag_group_id)).map((g) => ({ code: g.group_code as string, name: g.name }))
    : [];

  return (
    <Stack gap={0} data-testid="matching-panel">
      <Group gap="md" px="sm" py="xs" style={{ borderBottom: `1px solid ${DIVIDER}` }}>
        <Text fw={700}>Matching</Text>
        <Badge variant="light" size="lg" radius="xl" tt="none">{`Still needed ${totals.stillNeeded}`}</Badge>
        <Badge variant="light" size="lg" radius="xl" tt="none">{`Unassigned ${totals.unassigned}`}</Badge>
        {hint && <Text size="xs" c="dimmed" ml="auto">{hint}</Text>}
      </Group>
      {fillMeta && (
        <Group px="sm" py={6} bg={FILL_BANNER_BG} justify="space-between" style={{ borderBottom: `1px solid ${FILL_BANNER_BORDER}` }}>
          <Text size="sm">
            Filling <Text span fw={700}>{fillMeta.name}</Text> — tap each {isPlain(fillMeta) ? "puzzle" : "answer"} that belongs to it
          </Text>
          <Button size="compact-xs" variant="default" onClick={() => setSel(NONE)}>Done</Button>
        </Group>
      )}
      {phone ? (
        <>
          <SegmentedControl
            fullWidth
            size="xs"
            m="xs"
            value={tab}
            onChange={(v) => setTab(v as "answers" | "metas")}
            data={[
              { value: "answers", label: `Answers · ${answers.length + unsolved.length}` },
              { value: "metas", label: `Metas · need ${totals.stillNeeded}` },
            ]}
          />
          {tab === "answers" ? answersPane : metasPane}
          <Drawer
            opened={sheetOpen && selectedRow !== null}
            onClose={() => { setSheetOpen(false); setSel(NONE); }}
            position="bottom"
            size="auto"
            title={selectedRow ? `Place ${labelOf(selectedRow)} · ${selectedRow.puzzleName}` : ""}
          >
            <Stack gap={4}>
              {metas.map((g) => {
                const c = groupCount(g, display);
                return (
                  <UnstyledButton key={g.tag_group_id} onClick={() => tapMeta(g)} py={8} px="xs" style={{ borderBottom: `1px solid ${ROW_LINE}` }}>
                    <Group justify="space-between" wrap="nowrap">
                      <Text size="sm">{g.name}</Text>
                      <Text size="xs" c="dimmed">{formatNeed(c)}</Text>
                    </Group>
                  </UnstyledButton>
                );
              })}
              {groups.map((g) => (
                <UnstyledButton key={g.tag_group_id} onClick={() => tapMeta(g)} py={8} px="xs" style={{ borderBottom: `1px solid ${ROW_LINE}` }}>
                  <Group justify="space-between" wrap="nowrap">
                    <Text size="sm">{g.name}</Text>
                    <Text size="xs" c="dimmed">group</Text>
                  </Group>
                </UnstyledButton>
              ))}
              <UnstyledButton onClick={() => tapSpecial({ kind: "feedsNothing" })} py={8} px="xs">
                <Text size="sm" fs="italic">Feeds nothing</Text>
              </UnstyledButton>
              {selectedRow && canUnassign(selectedRow) && (
                <UnstyledButton onClick={() => tapSpecial({ kind: "unassign" })} py={8} px="xs">
                  <Text size="sm" fs="italic">Back to unassigned</Text>
                </UnstyledButton>
              )}
            </Stack>
          </Drawer>
        </>
      ) : (
        <Group align="flex-start" gap={0} wrap="nowrap">
          {answersPane}
          <div style={{ borderLeft: `1px solid ${DIVIDER}`, alignSelf: "stretch" }} />
          {metasPane}
        </Group>
      )}

      <ConfirmModal
        opened={confirm !== null}
        onClose={() => setConfirm(null)}
        onConfirm={() => { confirm?.run(); setConfirm(null); }}
        title={confirm?.title ?? ""}
        message={confirm?.message ?? ""}
        confirmLabel={confirm?.confirmLabel ?? "Place anyway"}
        confirmColor={confirm?.confirmColor}
      />
      {pick && (
        <AddToGroupPicker
          opened
          mode="add"
          onClose={() => setPick(null)}
          puzzleId={pick.puzzleId}
          items={pickItems}
          ownTargetCode={null}
          selfFeeds={false}
          selfInforms={false}
          onRetag={(_puzzleId, groupCode) => {
            const g = metas.find((m) => m.group_code === groupCode);
            if (g) alsoFeeds(pick, g);
          }}
        />
      )}
    </Stack>
  );
}

function ExpectInput({ initial, onSave, onCancel }: {
  initial: string;
  onSave: (text: string) => void;
  onCancel: () => void;
}) {
  const cancelled = useRef(false);
  return (
    <TextInput
      size="xs"
      w={56}
      ml="auto" // the cell is right-aligned, but a block input ignores text-align
      styles={{ input: { textAlign: "right" } }}
      autoFocus
      defaultValue={initial}
      aria-label="Expected answers"
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") {
          e.stopPropagation();
          cancelled.current = true;
          onCancel();
        }
      }}
      onBlur={(e) => {
        if (!cancelled.current) onSave(e.currentTarget.value);
      }}
    />
  );
}
