import {
  ActionIcon, Anchor, Badge, Button, Chip, Drawer, Group, Menu, Modal, ScrollArea, SegmentedControl, Stack, Table, Text,
  TextInput, UnstyledButton,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { IconExternalLink, IconRefresh } from "@tabler/icons-react";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError, useEditGiven, useGivenFeedsNothing, usePlaceGiven, useRebuildGivenMatching, useRemoveGiven, useSetGivenExpected,
} from "../api";
import { planEdit } from "../lib/given";
import {
  applyGivenOps, checkGivenExpectedInput, givenHint, givenOverfill, givenOverfillPrompt, givenRows, givenTap, givenTotals,
  reconcileGivenSelection,
  type GivenFilter, type GivenOp, type GivenRow, type GivenSelection, type GivenTap,
} from "../lib/givenMatching";
import { formatExpected, formatNeed, givenCount } from "../lib/matching";
import { rowActivate } from "../lib/rowActivate";
import type { HuntDetail, MiniPuzzle, Puzzle } from "../types";
import { notifyError } from "../util";
import { ConfirmModal } from "./ConfirmModal";

// The given-answers counterpart of the hunt's Matching panel (MatchingPanel.tsx): the same
// two tables worked by tap-then-tap, for one puzzle's given answers and its minis. Every
// decision (which rows show, what a tap does, what is shown at once, when a placement
// over-fills) comes from lib/givenMatching.ts; this file only draws and dispatches.

const NONE: GivenSelection = { kind: "none" };

/** The hunt panel's row colours, so the two panels read as one family. */
const rowBg = (kind: "sel" | "target" | "remove" | null) =>
  kind === "sel" ? "var(--mantine-color-blue-1)"
    : kind === "target" ? "var(--mantine-color-green-0)"
      : kind === "remove" ? "var(--mantine-color-red-1)" : undefined;

/** A pane's most height inside the modal (it shrinks to its rows): the viewport less the modal's chrome. */
const paneH = (phone: boolean) => (phone ? "max(300px, calc(100dvh - 250px))" : "max(320px, calc(100vh - 300px))");

interface Confirming { title: string; message: string; confirmLabel: string; run: () => void }
interface Editing { id: number; text: string; confirm: boolean }

export function GivenMatchingPanel({ puzzle, detail, layout, initialFilter = "unplaced", onBusyChange }: {
  /** The live cached puzzle (the drawer's copy), so another solver's changes show here. */
  puzzle: Puzzle;
  detail: HuntDetail;
  layout: "desktop" | "phone";
  /** For tests only: the filter the answers list opens on. */
  initialFilter?: GivenFilter;
  /** True while the panel holds something Escape should clear first (a selection, a menu, a
   *  question): the modal around it must not close on that Escape. */
  onBusyChange?: (busy: boolean) => void;
}) {
  const phone = layout === "phone";
  const uid = detail.hunt.uid;
  const place = usePlaceGiven(uid);
  const feeds = useGivenFeedsNothing(uid);
  const setExpected = useSetGivenExpected(uid);
  const rebuild = useRebuildGivenMatching(uid);
  const edit = useEditGiven(uid);
  const remove = useRemoveGiven(uid);

  const [sel, setSel] = useState<GivenSelection>(NONE);
  const [filter, setFilter] = useState<GivenFilter>(initialFilter);
  const [find, setFind] = useState("");
  const [tab, setTab] = useState<"answers" | "minis">("answers");
  const [sheetOpen, setSheetOpen] = useState(false);
  const [confirm, setConfirm] = useState<Confirming | null>(null);
  const [editingExpect, setEditingExpect] = useState<number | null>(null);
  const [menuFor, setMenuFor] = useState<number | null>(null);
  const [alsoFor, setAlsoFor] = useState<GivenRow | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);

  const given = puzzle.given_answers ?? [];
  const minis = puzzle.mini_puzzles;
  const rows = useMemo(() => givenRows(puzzle, filter, find), [puzzle, filter, find]);
  const allRows = useMemo(() => givenRows(puzzle, "all", ""), [puzzle]);
  const feedsNothingCount = useMemo(() => givenRows(puzzle, "feeds_nothing", "").length, [puzzle]);
  const totals = useMemo(() => givenTotals(puzzle), [puzzle]);
  const matchingSheet = puzzle.sheets?.find((s) => s.matching && s.url) ?? null;

  // Another solver's change arrived: the selected answer or the mini being filled may be gone.
  useEffect(() => {
    setSel((prev) => reconcileGivenSelection(prev, puzzle));
  }, [puzzle]);

  useEffect(() => {
    if (sel.kind === "none") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSel(NONE);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sel]);

  const busy = sel.kind !== "none" || confirm !== null || editingExpect !== null || menuFor !== null
    || alsoFor !== null || editing !== null || sheetOpen;
  useEffect(() => { onBusyChange?.(busy); }, [busy, onBusyChange]);
  useEffect(() => () => onBusyChange?.(false), [onBusyChange]);

  const selRow = sel.kind === "answer" ? allRows.find((r) => r.id === sel.id) ?? null : null;
  const fillMini = sel.kind === "fill" ? minis.find((m) => m.id === sel.miniId) ?? null : null;
  const answerText = (id: number) => given.find((a) => a.id === id)?.answer ?? "";
  const canUnplace = selRow !== null && (selRow.on.length > 0 || selRow.feedsNothing);

  /** Send each op through its hook, `shown` being the list after it and every op before it. */
  function dispatch(ops: GivenOp[]) {
    ops.forEach((op, i) => {
      if (op.answerId < 0) return; // a temporary answer: nothing to send
      const shown = applyGivenOps(puzzle, ops.slice(0, i + 1)).given_answers;
      if (op.kind === "feedsNothing") feeds.mutate({ puzzleId: puzzle.id, answerId: op.answerId, on: op.on, shown });
      else place.mutate({ puzzleId: puzzle.id, op, shown });
    });
  }

  /** Dispatch, asking first when a placement over-fills a mini past a confirmed count. */
  function commit(ops: GivenOp[]) {
    if (ops.length === 0) return;
    for (let i = 0; i < ops.length; i++) {
      const before = { ...puzzle, given_answers: applyGivenOps(puzzle, ops.slice(0, i)).given_answers };
      const over = givenOverfill(before, ops[i]);
      if (over) {
        const prompt = givenOverfillPrompt(over.mini, over.before, answerText(ops[i].answerId));
        setConfirm({ ...prompt, run: () => dispatch(ops) });
        return;
      }
    }
    dispatch(ops);
  }

  function tap(t: GivenTap) {
    const result = givenTap(sel, t, puzzle);
    setSel(result.sel);
    commit(result.ops);
    if (t.kind === "answer") {
      if (phone && result.sel.kind === "answer") setSheetOpen(true);
    } else {
      setSheetOpen(false);
      if (phone && t.kind === "mini" && result.sel.kind === "fill") setTab("answers");
    }
  }

  function saveExpected(m: MiniPuzzle, text: string) {
    setEditingExpect(null);
    const parsed = checkGivenExpectedInput(text);
    if (!parsed.ok) {
      notifications.show({ color: "red", message: parsed.message });
      return;
    }
    const c = givenCount(m, given);
    if (parsed.count === c.expected && (parsed.count === null || parsed.guess === !c.confirmed)) return; // unchanged
    setExpected.mutate({ parentId: puzzle.id, miniId: m.id, count: parsed.count, guess: parsed.guess });
  }

  function doRebuild() {
    rebuild.mutateAsync({ puzzleId: puzzle.id }).then(
      (r) => {
        if (r.problems.length === 0) notifications.show({ color: "green", message: "Matching tab rebuilt." });
        else notifications.show({ color: "yellow", message: r.problems.join("; "), autoClose: 10000 });
      },
      notifyError, // the hook does not toast its own failures
    );
  }

  // ---- edit, as the drawer's section does it (planEdit and its duplicate question) ----
  function sendEdit(e: Editing, body: { answer: string; confirm_duplicate: boolean }) {
    setEditing(null);
    edit.mutate({ puzzleId: puzzle.id, answerId: e.id, answer: body.answer, confirmDuplicate: body.confirm_duplicate }, {
      onError: (err) => {
        if (err instanceof ApiError && err.slug === "given_duplicate") setEditing({ ...e, confirm: true });
        else setEditing(e);
      },
    });
  }
  function doEdit(e: Editing, confirmed: boolean) {
    const decision = planEdit(given, e.id, e.text, confirmed);
    if ("unchanged" in decision) setEditing(null);
    else if ("ask" in decision) setEditing({ ...e, confirm: true });
    else sendEdit(e, decision.send);
  }

  const answerTone = (r: GivenRow): "sel" | "target" | "remove" | null =>
    sel.kind === "answer" && sel.id === r.id ? "sel"
      : fillMini ? (r.on.some((m) => m.id === fillMini.id) ? "remove" : "target") : null;

  const renderAnswer = (r: GivenRow) => {
    const isSel = sel.kind === "answer" && sel.id === r.id;
    const notOn = minis.filter((m) => !r.on.some((o) => o.id === m.id));
    const cells = (
      <>
        <Table.Td style={{ wordBreak: "break-word" }}>
          <Text size="sm" ff="monospace" fw={600}>{r.answer}</Text>
        </Table.Td>
        <Table.Td ta="right">{r.length}</Table.Td>
        <Table.Td style={{ wordBreak: "break-word" }}>
          {r.feedsNothing
            ? <Text size="sm" c="dimmed" fs="italic">Feeds nothing</Text>
            : <Text size="sm">{r.on.map((m) => m.name).join(", ")}</Text>}
        </Table.Td>
      </>
    );
    if (r.pending) {
      return (
        <Table.Tr key={r.id} style={{ opacity: 0.5 }}>
          {cells}
          <Table.Td w={32} />
        </Table.Tr>
      );
    }
    return (
      <Table.Tr
        key={r.id}
        style={{ cursor: "pointer", background: rowBg(answerTone(r)) }}
        onClick={() => tap({ kind: "answer", id: r.id })}
        {...rowActivate(() => tap({ kind: "answer", id: r.id }))}
        aria-pressed={isSel}
      >
        {cells}
        <Table.Td w={phone ? 44 : 32} onClick={(e) => e.stopPropagation()}>
          <Menu position="bottom-end" withinPortal shadow="md" opened={menuFor === r.id} onChange={(o) => setMenuFor(o ? r.id : null)}>
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" size={phone ? "lg" : "sm"} aria-label={`Actions for ${r.answer}`}>⋯</ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              {r.on.length > 0 && notOn.length > 0 && (
                <Menu.Item onClick={() => setAlsoFor(r)}>Also on…</Menu.Item>
              )}
              {r.on.map((m) => (
                <Menu.Item key={m.id} onClick={() => commit([{ kind: "remove", answerId: r.id, miniId: m.id }])}>
                  {`Take off ${m.name}`}
                </Menu.Item>
              ))}
              {(r.on.length > 0) && <Menu.Divider />}
              <Menu.Item onClick={() => setEditing({ id: r.id, text: r.answer, confirm: false })}>Edit</Menu.Item>
              <Menu.Item color="red" onClick={() => remove.mutate({ puzzleId: puzzle.id, answerId: r.id })}>Remove</Menu.Item>
            </Menu.Dropdown>
          </Menu>
        </Table.Td>
      </Table.Tr>
    );
  };

  const filterChips = (
    <Group gap={6}>
      {([["unplaced", "Unplaced"], ["all", "All"], ["feeds_nothing", "Feeds nothing"]] as const).map(([kind, label]) => (
        <Chip key={kind} size="xs" checked={filter === kind} onChange={() => setFilter(kind)}>{label}</Chip>
      ))}
    </Group>
  );

  const answersPane = (
    <Stack gap="xs" style={{ flex: 1, minWidth: 0 }}>
      <Stack gap={6} px="xs" pt="xs">
        <TextInput size="xs" placeholder="Find a given answer" aria-label="Find a given answer" value={find}
          onChange={(e) => setFind(e.currentTarget.value)} />
        {filterChips}
      </Stack>
      <ScrollArea.Autosize mah={paneH(phone)}>
        <Table highlightOnHover stickyHeader verticalSpacing={phone ? 10 : 4} data-testid="given-answers-table">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Answer</Table.Th>
              <Table.Th ta="right" w={44}>Len</Table.Th>
              <Table.Th>On</Table.Th>
              <Table.Th w={32} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map(renderAnswer)}
            {rows.length === 0 && (
              <Table.Tr><Table.Td colSpan={4}><Text size="sm" c="dimmed">No given answers match.</Text></Table.Td></Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </ScrollArea.Autosize>
    </Stack>
  );

  const miniTone = (m: MiniPuzzle): "sel" | "target" | null =>
    sel.kind === "fill" && sel.miniId === m.id ? "sel" : selRow ? "target" : null;

  const minisPane = (
    <Stack gap="xs" style={{ flex: 1, minWidth: 0 }}>
      <ScrollArea.Autosize mah={paneH(phone)}>
        <Table highlightOnHover stickyHeader verticalSpacing={phone ? 10 : 6} horizontalSpacing={6}
               style={{ whiteSpace: "nowrap" }} data-testid="given-minis-table">
          <Table.Thead>
            <Table.Tr>
              <Table.Th ta="right" w={28}>#</Table.Th>
              <Table.Th>Mini</Table.Th>
              <Table.Th ta="right">Assigned</Table.Th>
              <Table.Th ta="right">Expect</Table.Th>
              <Table.Th ta="right" pr="sm">Need</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {minis.map((m, i) => {
              const c = givenCount(m, given);
              return (
                <Table.Tr
                  key={m.id}
                  style={{ cursor: "pointer", background: rowBg(miniTone(m)) }}
                  onClick={() => tap({ kind: "mini", id: m.id })}
                  {...rowActivate(() => tap({ kind: "mini", id: m.id }))}
                  aria-pressed={sel.kind === "fill" && sel.miniId === m.id}
                >
                  <Table.Td ta="right"><Text size="sm" c="dimmed">{i + 1}</Text></Table.Td>
                  <Table.Td style={{ whiteSpace: "normal", wordBreak: "break-word" }}>
                    <Group gap={6}>
                      <Text size="sm">{m.name}</Text>
                      {m.solved && m.solution && <Badge color="green" variant="light" size="sm" tt="none">{m.solution}</Badge>}
                    </Group>
                  </Table.Td>
                  <Table.Td ta="right">{c.assigned}</Table.Td>
                  <Table.Td ta="right" onClick={(e) => e.stopPropagation()}>
                    {editingExpect === m.id ? (
                      <ExpectInput
                        initial={c.expected == null ? "" : formatExpected(c)}
                        onSave={(text) => saveExpected(m, text)}
                        onCancel={() => setEditingExpect(null)}
                      />
                    ) : (
                      <UnstyledButton title="Edit" onClick={() => setEditingExpect(m.id)} style={{ borderBottom: "1px dashed var(--mantine-color-gray-5)" }}>
                        {formatExpected(c)}
                      </UnstyledButton>
                    )}
                  </Table.Td>
                  <Table.Td ta="right" pr="sm">
                    <Text size="sm" span c={c.need != null && c.need < 0 ? "orange.8" : c.need === 0 ? "green.8" : undefined} fw={c.need != null && c.need < 0 ? 600 : undefined}>
                      {formatNeed(c)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              );
            })}
            {minis.length === 0 && (
              <Table.Tr><Table.Td colSpan={5}><Text size="sm" c="dimmed">No minis.</Text></Table.Td></Table.Tr>
            )}
            <Table.Tr style={{ cursor: "pointer", background: selRow ? rowBg("target") : undefined }}
                      onClick={() => tap({ kind: "feedsNothing" })} {...rowActivate(() => tap({ kind: "feedsNothing" }))}>
              <Table.Td />
              <Table.Td style={{ whiteSpace: "normal" }}><Text size="sm" fs="italic">Feeds nothing</Text></Table.Td>
              <Table.Td ta="right">{feedsNothingCount}</Table.Td>
              <Table.Td /><Table.Td />
            </Table.Tr>
            {canUnplace && (
              <Table.Tr style={{ cursor: "pointer", background: rowBg("target") }}
                        onClick={() => tap({ kind: "unplace" })} {...rowActivate(() => tap({ kind: "unplace" }))}>
                <Table.Td />
                <Table.Td colSpan={4}><Text size="sm" fs="italic">Back to unplaced</Text></Table.Td>
              </Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </ScrollArea.Autosize>
    </Stack>
  );

  const hint = givenHint(sel, puzzle);

  return (
    <Stack gap={0} data-testid="given-matching-panel">
      <Group gap="sm" px="sm" py="xs" style={{ borderBottom: "1px solid var(--mantine-color-gray-3)" }}>
        <Badge variant="light" size="lg" radius="xl" tt="none">{`Still needed ${totals.stillNeeded}`}</Badge>
        <Badge variant="light" size="lg" radius="xl" tt="none">{`Unplaced ${totals.unplaced}`}</Badge>
        {!phone && <Text size="xs" c="dimmed">{hint}</Text>}
        <Group gap="xs" ml="auto">
          {matchingSheet && (
            <Anchor href={matchingSheet.url!} target="_blank" rel="noopener noreferrer" size="sm">
              <Group gap={4} wrap="nowrap" component="span"><IconExternalLink size={14} />Open matching tab</Group>
            </Anchor>
          )}
          {detail.hunt.can_manage && (
            <Button size="compact-xs" variant="default" leftSection={<IconRefresh size={12} />}
              loading={rebuild.isPending} onClick={doRebuild}>
              Rebuild tab
            </Button>
          )}
        </Group>
        {phone && <Text size="xs" c="dimmed" w="100%">{hint}</Text>}
      </Group>
      {fillMini && (
        <Group px="sm" py={6} bg="yellow.0" justify="space-between" wrap="nowrap" style={{ borderBottom: "1px solid var(--mantine-color-yellow-3)" }}>
          <Text size="sm">
            Filling <Text span fw={700}>{fillMini.name}</Text> — tap each answer that belongs to it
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
            onChange={(v) => setTab(v as "answers" | "minis")}
            data={[
              { value: "answers", label: `Answers · ${rows.length}` },
              { value: "minis", label: `Minis · need ${totals.stillNeeded}` },
            ]}
          />
          {tab === "answers" ? answersPane : minisPane}
          <Drawer
            opened={sheetOpen && selRow !== null}
            onClose={() => { setSheetOpen(false); setSel(NONE); }}
            position="bottom"
            size="auto"
            // size="auto" alone leaves Mantine 7's sheet full height (its size variable comes out
            // empty), so the content is told to hug its rows.
            styles={{ content: { height: "auto" } }}
            title={selRow ? `Place ${selRow.answer}` : ""}
          >
            <Stack gap={0}>
              {minis.map((m) => (
                <UnstyledButton key={m.id} onClick={() => tap({ kind: "mini", id: m.id })} py={12} px="xs"
                  style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}>
                  <Group justify="space-between" wrap="nowrap">
                    <Text size="sm">
                      {m.name}
                      {selRow?.on.some((o) => o.id === m.id) && <Text span size="xs" c="dimmed">{"  (on it)"}</Text>}
                    </Text>
                    <Text size="xs" c="dimmed">{formatNeed(givenCount(m, given))}</Text>
                  </Group>
                </UnstyledButton>
              ))}
              <UnstyledButton onClick={() => tap({ kind: "feedsNothing" })} py={12} px="xs"
                style={{ borderBottom: canUnplace ? "1px solid var(--mantine-color-gray-2)" : undefined }}>
                <Text size="sm" fs="italic">Feeds nothing</Text>
              </UnstyledButton>
              {canUnplace && (
                <UnstyledButton onClick={() => tap({ kind: "unplace" })} py={12} px="xs">
                  <Text size="sm" fs="italic">Back to unplaced</Text>
                </UnstyledButton>
              )}
            </Stack>
          </Drawer>
        </>
      ) : (
        <Group align="flex-start" gap={0} wrap="nowrap">
          {answersPane}
          <div style={{ borderLeft: "1px solid var(--mantine-color-gray-3)", alignSelf: "stretch" }} />
          {minisPane}
        </Group>
      )}

      <ConfirmModal
        opened={confirm !== null}
        onClose={() => setConfirm(null)}
        onConfirm={() => { confirm?.run(); setConfirm(null); }}
        title={confirm?.title ?? ""}
        message={confirm?.message ?? ""}
        confirmLabel={confirm?.confirmLabel ?? "Place anyway"}
      />

      <Modal opened={alsoFor !== null} onClose={() => setAlsoFor(null)} size="xs" centered
        title={alsoFor ? `Also put ${alsoFor.answer} on` : ""}>
        <Stack gap={0}>
          {alsoFor && minis.filter((m) => !alsoFor.on.some((o) => o.id === m.id)).map((m) => (
            <UnstyledButton key={m.id} py={10} px="xs" style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}
              onClick={() => {
                const row = alsoFor;
                setAlsoFor(null);
                commit([{ kind: "place", answerId: row.id, miniId: m.id, mode: "add" }]);
              }}>
              <Group justify="space-between" wrap="nowrap">
                <Text size="sm">{m.name}</Text>
                <Text size="xs" c="dimmed">{formatNeed(givenCount(m, given))}</Text>
              </Group>
            </UnstyledButton>
          ))}
        </Stack>
      </Modal>

      <Modal opened={editing !== null} onClose={() => setEditing(null)} size="sm" centered title="Edit given answer">
        {editing && (
          <Stack gap="xs">
            <TextInput size="sm" aria-label="Given answer" value={editing.text} data-autofocus
              onChange={(ev) => setEditing({ ...editing, text: ev.currentTarget.value, confirm: false })}
              onKeyDown={(ev) => { if (ev.key === "Enter" && editing.text.trim()) doEdit(editing, editing.confirm); }} />
            {editing.confirm && (
              <Text size="xs">Another given answer is already {editing.text.trim().toUpperCase()}. Change it anyway?</Text>
            )}
            <Group gap="xs" justify="flex-end">
              <Button size="xs" variant="default" onClick={() => setEditing(null)}>Cancel</Button>
              <Button size="xs" disabled={!editing.text.trim()} onClick={() => doEdit(editing, editing.confirm)}>Change</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}

/** The hunt panel's inline expected-count edit (MatchingPanel.tsx), the same few lines. */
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
      ml="auto"
      styles={{ input: { textAlign: "right" } }}
      autoFocus
      defaultValue={initial}
      aria-label="Expected given answers"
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
