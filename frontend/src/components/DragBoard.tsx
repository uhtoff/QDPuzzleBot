import { memo, useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Card,
  Group,
  Loader,
  Menu,
  Paper,
  ScrollArea,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Transition,
} from "@mantine/core";
import { IconCheck, IconDotsVertical, IconX } from "@tabler/icons-react";
import { notifications } from "@mantine/notifications";
import type { BoardGroup, HuntDetail, Puzzle } from "../types";
import {
  useConvertToFeeder,
  useConvertToFeederPreview,
  useConvertToMeta,
  useMakeGroupTarget,
  useConvertToCapstone,
  useConvertToRunaround,
  useChangeGroupType,
  useDeletePuzzle,
  useDeleteRound,
  useMakeMinimeta,
  useRemoveMinimeta,
  useRenameGroup,
  useFeedsNothing,
  usePlaceAnswer,
  useRetagPuzzle,
  type EdgeType,
  type RetagMode,
  ApiError,
} from "../api";
import { formatStatus, notifyError, showSheetWarning, sortPuzzles, statusColor } from "../util";
import { trackInToast } from "../lib/progressToast";
import { answerProgress } from "../lib/answers";
import { puzzlesById } from "../lib/boardPuzzles";
import { answerTargetCodes, chipDropAction, chipsFor, isRealGroup, type BoardBucket } from "../lib/placements";
import { groupTarget } from "../lib/groupTarget";
import { canMakeTarget, makeTargetErrorOutcome, makeTargetLabel, makeTargetToast, targetKind } from "../lib/makeTarget";
import { MakeTargetModal, type OldTarget } from "./MakeTargetModal";
import { AddToGroupPicker } from "./AddToGroupPicker";
import { MatchingPanel } from "./MatchingPanel";
import { huntTotals, overfillFor, overfillPrompt, panelPuzzles, type PendingOp } from "../lib/matching";
import { loadMatchingOpen, saveMatchingOpen } from "../lib/matchingOpen";
import { AnswerChip, type AnswerOps } from "./AnswerChip";
import { ConfirmModal } from "./ConfirmModal";
import { getKind, kindAccentVar } from "./MetaBadge";
import { TypedConfirmModal } from "./TypedConfirmModal";
import { DeleteRoundModal } from "./DeleteRoundModal";
import { ExtractCategoryModal, FoldCategoryModal } from "./CategoryModals";
import { Lingering } from "./Lingering";
import { useLingering } from "../hooks/useLingering";

/** Stand-in for the Feeds Nothing bucket when the payload has none: an empty
 *  drop column shown only while a card is being dragged. */
const FEEDS_NOTHING_EMPTY: BoardGroup = {
  tag_group_id: -1,
  name: "Feeds Nothing",
  group_code: null,
  bucket: "feeds_nothing",
  puzzles: [],
  target_solution: null,
  target_solved: false,
  num_feeders: 0,
  num_solved_feeders: 0,
  rollup_stale: false,
  rollup_error: null,
  source_mode: "round",
  group_type: null,
  target_puzzle_id: null,
};

interface MetaOption {
  code: string;
  name: string;
}

interface PendingCardAction {
  title: string;
  message: string;
  onConfirm: () => void;
}

/**
 * Compute addable/moveable candidate groups for a puzzle.
 *
 * Groups this puzzle is not already in (candidates for "add"). A meta may also
 * be added to its OWN group so it feeds itself in a loop — that group is in
 * inCodes (the meta is its target with a 'none' self-edge) but stays addable
 * until the self-edge is actually feeding.
 *
 * Candidates for "Move to group…" — any group this puzzle isn't already in
 * (a plain move replaces its only membership, so no self-target rows here).
 */
function pickerCandidates(puzzle: Puzzle, metas: MetaOption[]) {
  const inCodes = new Set(puzzle.rounds.map((r) => r.group_code).filter(Boolean));
  const ownTarget = puzzle.rounds.find((r) => r.is_target_of) ?? null;
  const ownTargetCode = ownTarget?.group_code ?? null;
  const selfFeeds = ownTarget?.edges.includes("feeds") ?? false;
  const selfInforms = ownTarget?.edges.includes("informs") ?? false;
  const addable = metas.filter(
    (m) => !inCodes.has(m.code) || (m.code === ownTargetCode && (!selfFeeds || !selfInforms)),
  );
  const moveable = metas.filter((m) => !inCodes.has(m.code));
  return { ownTargetCode, selfFeeds, selfInforms, addable, moveable };
}

interface CardProps {
  puzzle: Puzzle;
  dragId: string;
  columnGroupCode: string | null;
  columnName: string;
  columnGroup: BoardGroup;
  onMakeTarget: (group: BoardGroup, puzzle: Puzzle) => void;
  metas: MetaOption[];
  onRetag: (puzzleId: number, groupCode: string, mode: RetagMode, edge?: EdgeType) => void;
  onOpenPicker: (puzzleId: number, mode: "add" | "move") => void;
  onPendingAction: (action: PendingCardAction) => void;
  onDeletePuzzle: (puzzle: Puzzle) => void;
  onMakeMinimeta: (puzzleId: number) => void;
  onRemoveMinimeta: (puzzle: Puzzle) => void;
  onConvertToMeta: (puzzleId: number) => void;
  onConvertToCapstone: (puzzleId: number) => void;
  onConvertToRunaround: (puzzleId: number) => void;
  answerOps: AnswerOps;
  columnId: number;
  isOrganiser: boolean;
  isPending: boolean;
}

const PuzzleCard = memo(function PuzzleCard({
  puzzle,
  dragId,
  columnGroupCode,
  columnName,
  columnGroup,
  onMakeTarget,
  metas,
  onRetag,
  onOpenPicker,
  onPendingAction,
  onDeletePuzzle,
  onMakeMinimeta,
  onRemoveMinimeta,
  onConvertToMeta,
  onConvertToCapstone,
  onConvertToRunaround,
  answerOps,
  columnId,
  isOrganiser,
  isPending,
}: CardProps) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: dragId,
    disabled: isPending,
    data: { puzzleId: puzzle.id, sourceGroupCode: columnGroupCode, sourceBucket: columnGroup.bucket ?? null },
  });
  // Mount the Floating-UI Menu only when the user actually clicks the kebab button.
  const [menuOpen, setMenuOpen] = useState(false);

  // A feeder that belongs to more than one meta is at risk: a plain drag is a
  // "move", which detaches it from all of its other metas. Flag it on the card.
  const metaCount = puzzle.rounds.filter((r) => r.group_code).length;
  const multiMeta = !puzzle.is_meta && metaCount > 1;
  // Arrange is space-constrained (narrow columns), so the puzzle's kind shows
  // as a coloured left-edge line instead of the MetaBadge used elsewhere.
  const kind = getKind(puzzle);
  const chips = chipsFor(puzzle, columnGroup);

  // Only compute candidate lists and remove eligibility while the menu is open.
  const menuData = menuOpen ? pickerCandidates(puzzle, metas) : null;
  const here = menuOpen ? puzzle.rounds.find((r) => r.group_code === columnGroupCode) : null;
  const canRemove = menuOpen && columnGroupCode != null && here != null && !here.is_target_of;

  const kebabButton = (
    /* stopPropagation so opening the menu doesn't start a drag */
    <ActionIcon
      variant="subtle"
      color="gray"
      size="sm"
      onPointerDown={(e) => e.stopPropagation()}
      onClick={!menuOpen ? () => setMenuOpen(true) : undefined}
      aria-label="Puzzle actions"
    >
      <IconDotsVertical size={15} />
    </ActionIcon>
  );

  return (
    <Card
      ref={setNodeRef}
      withBorder
      padding="xs"
      radius="sm"
      style={{
        transform: transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
        opacity: isDragging ? 0.4 : isPending ? 0.5 : 1,
        cursor: "grab",
        backgroundColor: puzzle.solved ? "var(--mantine-color-green-light)" : undefined,
        borderLeft: kind ? `4px solid ${kindAccentVar(kind)}` : undefined,
      }}
      {...listeners}
      {...attributes}
    >
      <Group gap={6} wrap="nowrap" justify="space-between">
        <Group gap={4} wrap="nowrap" style={{ minWidth: 0 }}>
          {multiMeta && (
            <Badge
              size="xs"
              color="orange"
              variant="light"
              title={`In ${metaCount} groups — dragging moves it and removes it from the others`}
            >
              {metaCount} groups
            </Badge>
          )}
          <Text size="sm" fw={puzzle.is_meta ? 600 : 400} lineClamp={1}>
            {puzzle.name}
          </Text>
        </Group>
        {!menuOpen ? (
          kebabButton
        ) : (
          <Menu opened={menuOpen} onChange={setMenuOpen} position="bottom-end" withinPortal shadow="md" width={220}>
            <Menu.Target>{kebabButton}</Menu.Target>
            <Menu.Dropdown onPointerDown={(e) => e.stopPropagation()}>
              {menuData!.addable.length === 0 ? (
                <Menu.Item disabled>Already in all groups</Menu.Item>
              ) : (
                <Menu.Item
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenPicker(puzzle.id, "add");
                  }}
                >
                  Add to group…
                </Menu.Item>
              )}
              {menuData!.moveable.length > 0 && (
                <Menu.Item
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenPicker(puzzle.id, "move");
                  }}
                >
                  Move to group…
                </Menu.Item>
              )}
              {/* Any puzzle may feed nothing, a meta included (user, 2026-12-10). */}
              <Menu.Item
                onClick={() => {
                  setMenuOpen(false);
                  answerOps.onFeedsNothing(puzzle.id, !puzzle.feeds_nothing, null);
                }}
              >
                {puzzle.feeds_nothing ? "Feeds something" : "Feeds nothing"}
              </Menu.Item>
              {/* A meta feeding its own group: the way back to a plain meta, its answers
                  off the group (user, 2026-12-10). */}
              {here?.is_target_of && here.edges.includes("feeds") && (
                <Menu.Item
                  onClick={() => {
                    setMenuOpen(false);
                    onRetag(puzzle.id, columnGroupCode!, "add", "target");
                  }}
                >
                  Stop feeding itself
                </Menu.Item>
              )}
              {canRemove && (
                <>
                  <Menu.Divider />
                  <Menu.Item
                    color="red"
                    onClick={() => {
                      setMenuOpen(false);
                      onRetag(puzzle.id, columnGroupCode!, "remove");
                    }}
                  >
                    Remove from {columnName}
                  </Menu.Item>
                </>
              )}
              {menuOpen && canMakeTarget(puzzle, columnGroup, isOrganiser) && (
                <>
                  <Menu.Divider />
                  <Menu.Item
                    color="grape"
                    onClick={() => {
                      setMenuOpen(false);
                      onMakeTarget(columnGroup, puzzle);
                    }}
                  >
                    {makeTargetLabel(columnGroup)}
                  </Menu.Item>
                </>
              )}
              {puzzle.is_minimeta && !puzzle.solved && (
                <>
                  <Menu.Divider />
                  <Menu.Item
                    color="red"
                    onClick={() => {
                      setMenuOpen(false);
                      onRemoveMinimeta(puzzle);
                    }}
                  >
                    Remove minimeta status…
                  </Menu.Item>
                </>
              )}
              {!puzzle.is_minimeta && (
                <>
                  <Menu.Divider />
                  {!puzzle.is_meta && !puzzle.solved && (
                    <Menu.Item
                      color="grape"
                      onClick={() => {
                        setMenuOpen(false);
                        onPendingAction({
                          title: "Make minimeta",
                          message: `Mark "${puzzle.name}" as a minimeta?`,
                          onConfirm: () => onMakeMinimeta(puzzle.id),
                        });
                      }}
                    >
                      Make minimeta
                    </Menu.Item>
                  )}
                  {!puzzle.is_meta && (
                    <Menu.Item
                      color="grape"
                      onClick={() => {
                        setMenuOpen(false);
                        onPendingAction({
                          title: "Convert to meta",
                          message: `Convert "${puzzle.name}" to a meta? This creates a new meta group around it.`,
                          onConfirm: () => onConvertToMeta(puzzle.id),
                        });
                      }}
                    >
                      Convert to meta
                    </Menu.Item>
                  )}
                  <Menu.Item
                    color="grape"
                    onClick={() => {
                      setMenuOpen(false);
                      onPendingAction({
                        title: "Convert to capstone",
                        message: puzzle.is_meta
                          ? `Convert "${puzzle.name}" to a capstone? Its feeders' feeds tags flip to informs.`
                          : `Convert "${puzzle.name}" to a capstone? This creates a capstone group around it; other puzzles can then inform it.`,
                        onConfirm: () => onConvertToCapstone(puzzle.id),
                      });
                    }}
                  >
                    Convert to capstone
                  </Menu.Item>
                  <Menu.Item
                    color="grape"
                    onClick={() => {
                      setMenuOpen(false);
                      onPendingAction({
                        title: "Convert to runaround",
                        message: puzzle.is_meta
                          ? `Convert "${puzzle.name}" to a runaround? Membership tags are kept.`
                          : `Convert "${puzzle.name}" to a runaround? This creates a runaround group around it.`,
                        onConfirm: () => onConvertToRunaround(puzzle.id),
                      });
                    }}
                  >
                    Convert to runaround
                  </Menu.Item>
                </>
              )}
              {isOrganiser && !puzzle.is_meta && (
                <>
                  <Menu.Divider />
                  <Menu.Item
                    color="red"
                    onClick={() => {
                      setMenuOpen(false);
                      onDeletePuzzle(puzzle);
                    }}
                  >
                    Delete puzzle…
                  </Menu.Item>
                </>
              )}
            </Menu.Dropdown>
          </Menu>
        )}
      </Group>
      {puzzle.solved && puzzle.solution && puzzle.answers.length < 2 ? (
        <Text size="xs" ff="monospace" c="green" mt={2}>
          {puzzle.solution}
        </Text>
      ) : (
        <Group gap={4} mt={4}>
          {puzzle.status && (
            <Badge size="xs" variant="light" color={statusColor(puzzle.status)}>
              {formatStatus(puzzle.status)}
            </Badge>
          )}
          {answerProgress(puzzle) && (
            <Badge size="xs" variant="outline" color="gray">
              {answerProgress(puzzle)}
            </Badge>
          )}
        </Group>
      )}
      {chips.length > 0 && (
        <Group gap={4} mt={4}>
          {chips.map((a) => (
            <AnswerChip key={a.id} puzzle={puzzle} answer={a} columnId={columnId} ops={answerOps} />
          ))}
        </Group>
      )}
      {isPending && (
        <Group gap={4} mt={4}>
          <Loader size="xs" color="blue" />
          <Text size="xs" c="dimmed">Retagging...</Text>
        </Group>
      )}
    </Card>
  );
});

const Column = memo(function Column({
  group,
  metas,
  pendingIds,
  convertingTo,
  isOrganiser,
  onRetag,
  onOpenPicker,
  onPendingAction,
  onDeletePuzzle,
  onMakeMinimeta,
  onRemoveMinimeta,
  onConvertToMeta,
  onConvertToCapstone,
  onConvertToRunaround,
  onMakeTarget,
  answerOps,
  onRenameGroup,
  onChangeType,
  onConvertGroupToFeeder,
  onExtractCategory,
  onFoldCategory,
  onDeleteGroup,
}: {
  group: BoardGroup;
  metas: MetaOption[];
  pendingIds: Set<number>;
  /** The type this group is being changed to, while that request runs. */
  convertingTo?: string;
  isOrganiser: boolean;
  onRetag: (puzzleId: number, groupCode: string, mode: RetagMode, edge?: EdgeType) => void;
  onOpenPicker: (puzzleId: number, mode: "add" | "move") => void;
  onPendingAction: (action: PendingCardAction) => void;
  onDeletePuzzle: (puzzle: Puzzle) => void;
  onMakeMinimeta: (puzzleId: number) => void;
  onRemoveMinimeta: (puzzle: Puzzle) => void;
  onConvertToMeta: (puzzleId: number) => void;
  onConvertToCapstone: (puzzleId: number) => void;
  onConvertToRunaround: (puzzleId: number) => void;
  onMakeTarget: (group: BoardGroup, puzzle: Puzzle) => void;
  answerOps: AnswerOps;
  onRenameGroup: (tagGroupId: number, name: string) => void;
  onChangeType: (group: BoardGroup, type: string) => void;
  onConvertGroupToFeeder: (group: BoardGroup) => void;
  onExtractCategory: (group: BoardGroup) => void;
  onFoldCategory: (group: BoardGroup) => void;
  onDeleteGroup: (group: BoardGroup) => void;
}) {
  // The Unassigned and Feeds Nothing buckets are drop targets too (not real
  // groups: no rename, no menu). Dropping on Unassigned clears a puzzle from all
  // metas; the drop data carries groupCode null plus the bucket name.
  const isUnassigned = !isRealGroup(group);
  const [editing, setEditing] = useState(false);
  const [temp, setTemp] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const commitRename = () => {
    const newName = temp.trim();
    if (newName && newName !== group.name) onRenameGroup(group.tag_group_id, newName);
    setEditing(false);
  };
  const { setNodeRef, isOver } = useDroppable({
    id: group.bucket ? `bucket:${group.bucket}` : `meta:${group.group_code}`,
    data: { groupCode: group.group_code, bucket: group.bucket ?? null, tagGroupId: group.tag_group_id },
  });
  // A plain group / Unassigned Feeders has no target, so no kind line — only a
  // group with a target (meta/capstone/metameta/runaround) carries one, in the
  // target puzzle's own kind colour.
  const targetPuzzle = groupTarget(group);
  const kind = targetPuzzle ? getKind(targetPuzzle) : null;

  const sortedPuzzles = useMemo(
    () => sortPuzzles(group.puzzles, group.group_code),
    [group.puzzles, group.group_code],
  );

  const groupMenuButton = (
    <ActionIcon
      variant="subtle"
      color="gray"
      size="sm"
      aria-label="Group actions"
      disabled={convertingTo !== undefined}
      onClick={!menuOpen ? () => setMenuOpen(true) : undefined}
    >
      <IconDotsVertical size={15} />
    </ActionIcon>
  );

  return (
    <Paper
      ref={setNodeRef}
      withBorder
      p="xs"
      radius="md"
      w={260}
      style={{
        flex: "0 0 auto",
        outline: isOver ? "2px solid var(--mantine-color-blue-5)" : undefined,
        opacity: convertingTo !== undefined ? 0.6 : isUnassigned && !isOver ? 0.85 : 1,
        borderLeft: kind ? `4px solid ${kindAccentVar(kind)}` : undefined,
        backgroundColor: group.target_solved ? "var(--mantine-color-green-light)" : undefined,
      }}
    >
      <Group justify="space-between" mb="xs">
        <Group gap={6}>
          {editing ? (
            // No close-on-blur: clicking away used to drop the edit silently.
            // Enter or the tick saves; Escape or the cross abandons.
            <Group gap={2} wrap="nowrap">
              <TextInput
                size="xs"
                w={150}
                value={temp}
                onChange={(e) => setTemp(e.currentTarget.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitRename();
                  if (e.key === "Escape") setEditing(false);
                }}
                autoFocus
              />
              <ActionIcon variant="light" color="green" size="sm" aria-label="Save group name" onClick={commitRename}>
                <IconCheck size={14} />
              </ActionIcon>
              <ActionIcon variant="subtle" color="gray" size="sm" aria-label="Cancel rename" onClick={() => setEditing(false)}>
                <IconX size={14} />
              </ActionIcon>
            </Group>
          ) : (
            <Text
              fw={600}
              size="sm"
              lineClamp={1}
              style={isUnassigned ? undefined : { cursor: "pointer" }}
              onClick={
                isUnassigned
                  ? undefined
                  : () => {
                      setEditing(true);
                      setTemp(group.name);
                    }
              }
            >
              {group.name}
            </Text>
          )}
        </Group>
        <Group gap={4} wrap="nowrap">
          <Text size="xs" c="dimmed">
            {group.num_solved_feeders}/{group.num_feeders}
          </Text>
          {!isUnassigned && (
            !menuOpen ? (
              groupMenuButton
            ) : (
              <Menu opened={menuOpen} onChange={setMenuOpen} position="bottom-end" withinPortal shadow="md" width={230}>
                <Menu.Target>{groupMenuButton}</Menu.Target>
                <Menu.Dropdown>
                  <Menu.Label>Change type</Menu.Label>
                  {["Metapuzzle", "Group", "Capstone", "Runaround"]
                    .filter((t) => t !== group.group_type)
                    .map((t) => (
                      <Menu.Item
                        key={t}
                        onClick={() => {
                          setMenuOpen(false);
                          onChangeType(group, t);
                        }}
                      >
                        {t}
                      </Menu.Item>
                    ))}
                  {(group.target_puzzle_id ?? 0) > 0 && (
                    <>
                      <Menu.Divider />
                      <Menu.Item
                        color="orange"
                        onClick={() => {
                          setMenuOpen(false);
                          onConvertGroupToFeeder(group);
                        }}
                      >
                        Convert to feeder (keep puzzle)…
                      </Menu.Item>
                      <Menu.Divider />
                      <Menu.Label>Discord category</Menu.Label>
                      {group.own_category ? (
                        <Menu.Item
                          onClick={() => {
                            setMenuOpen(false);
                            onFoldCategory(group);
                          }}
                        >
                          Fold into another category…
                        </Menu.Item>
                      ) : (
                        <Menu.Item
                          onClick={() => {
                            setMenuOpen(false);
                            onExtractCategory(group);
                          }}
                        >
                          Extract to own category…
                        </Menu.Item>
                      )}
                    </>
                  )}
                  <Menu.Divider />
                  <Menu.Item
                    color="red"
                    onClick={() => {
                      setMenuOpen(false);
                      onDeleteGroup(group);
                    }}
                  >
                    Delete group…
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            )
          )}
        </Group>
      </Group>
      {convertingTo !== undefined && (
        <Group gap={6} mb="xs" wrap="nowrap">
          <Loader size="xs" color="grape" />
          <Text size="xs" c="dimmed">Converting to {convertingTo}…</Text>
        </Group>
      )}
      <Stack gap={6}>
        {sortedPuzzles.map((p) => (
          <PuzzleCard
            key={`${group.tag_group_id}-${p.id}`}
            puzzle={p}
            dragId={`${group.tag_group_id}:${p.id}`}
            columnGroupCode={group.group_code}
            columnName={group.name}
            columnGroup={group}
            onMakeTarget={onMakeTarget}
            metas={metas}
            onRetag={onRetag}
            onOpenPicker={onOpenPicker}
            onPendingAction={onPendingAction}
            onDeletePuzzle={onDeletePuzzle}
            onMakeMinimeta={onMakeMinimeta}
            onRemoveMinimeta={onRemoveMinimeta}
            onConvertToMeta={onConvertToMeta}
            onConvertToCapstone={onConvertToCapstone}
            onConvertToRunaround={onConvertToRunaround}
            answerOps={answerOps}
            columnId={group.tag_group_id}
            isOrganiser={isOrganiser}
            isPending={pendingIds.has(p.id)}
          />
        ))}
      </Stack>
    </Paper>
  );
});

/**
 * Sticky mini-scrollbar mirroring the board's horizontal ScrollArea.
 *
 * Isolated in its own component and driven via ResizeObserver + direct DOM
 * scroll listeners so measuring overflow on mount and scrolling horizontally
 * NEVER trigger a re-render of DragBoard or its columns/cards.
 */
function BoardHorizontalScrollbar({
  viewportRef,
  board,
}: {
  viewportRef: RefObject<HTMLDivElement | null>;
  board: BoardGroup[];
}) {
  const [maxScroll, setMaxScroll] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;

    const measure = () => {
      const max = Math.max(0, el.scrollWidth - el.clientWidth);
      setMaxScroll((prev) => (prev === max ? prev : max));
      if (inputRef.current) inputRef.current.value = String(el.scrollLeft);
    };

    const onScroll = () => {
      if (inputRef.current) inputRef.current.value = String(el.scrollLeft);
    };

    const raf = requestAnimationFrame(measure);
    el.addEventListener("scroll", onScroll, { passive: true });
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(measure);
      ro.observe(el);
      if (el.firstElementChild) ro.observe(el.firstElementChild);
    }

    return () => {
      cancelAnimationFrame(raf);
      el.removeEventListener("scroll", onScroll);
      ro?.disconnect();
    };
  }, [viewportRef, board]);

  if (maxScroll <= 0) return null;

  return (
    <Box
      style={{ position: "sticky", bottom: 0, zIndex: 10 }}
      bg="var(--mantine-color-body)"
      py={4}
      px={2}
    >
      <input
        ref={inputRef}
        type="range"
        aria-label="Scroll groups horizontally"
        min={0}
        max={maxScroll}
        defaultValue={viewportRef.current?.scrollLeft ?? 0}
        onChange={(e) => {
          const el = viewportRef.current;
          if (el) el.scrollLeft = Number(e.target.value);
        }}
        style={{ width: "100%" }}
      />
    </Box>
  );
}

export const DragBoard = memo(function DragBoard({ detail, uid, isNarrow = false }: { detail: HuntDetail; uid: string; isNarrow?: boolean }) {
  const renameGroup = useRenameGroup(uid);
  const retag = useRetagPuzzle(uid);
  const placeAnswer = usePlaceAnswer(uid);
  const feedsNothing = useFeedsNothing(uid);
  const convert = useConvertToFeeder(uid);
  const deletePuzzleMut = useDeletePuzzle(uid);
  const makeMinimeta = useMakeMinimeta(uid);
  const removeMinimeta = useRemoveMinimeta(uid);
  const convertToMeta = useConvertToMeta(uid);
  const convertToCapstone = useConvertToCapstone(uid);
  const convertToRunaround = useConvertToRunaround(uid);
  const changeType = useChangeGroupType(uid);
  const makeGroupTarget = useMakeGroupTarget(uid);
  const deleteRoundMut = useDeleteRound(uid);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));
  const [active, setActive] = useState<Puzzle | null>(null);
  // Matching panel: a remembered slide-out on desktop; on a phone a Matching | Board switch.
  const [matchingOpen, setMatchingOpen] = useState(loadMatchingOpen);
  const [narrowTab, setNarrowTab] = useState<"matching" | "board">("matching");
  const toggleMatching = () => {
    const next = !matchingOpen;
    setMatchingOpen(next);
    saveMatchingOpen(next);
  };
  const totals = useMemo(() => huntTotals(detail.board, panelPuzzles(detail.board)), [detail.board]);
  const slideOutOpen = !isNarrow && matchingOpen;
  const narrowMatching = isNarrow && narrowTab === "matching";
  // Single lifted Add/Move picker shared across all cards on the board.
  // answerId set = the picker acts on one answer's placement, not the puzzle's tags.
  const [pickerTarget, setPickerTarget] = useState<{ puzzleId: number; mode: "add" | "move"; answerId?: number } | null>(null);
  // An answer chip being dragged (for the overlay).
  const [activeAnswer, setActiveAnswer] = useState<{ puzzle: Puzzle; answerId: number } | null>(null);
  // Single lifted ConfirmModal for card menu actions (minimeta / convert-to-*).
  const [cardConfirm, setCardConfirm] = useState<PendingCardAction | null>(null);
  // The metapuzzle awaiting a convert-to-feeder confirm (null = modal closed).
  const [convertTarget, setConvertTarget] = useState<Puzzle | null>(null);
  // Preview the orphan impact only while the confirm modal is open for a target.
  // Dialogs are mounted only while in use; the lingering value keeps what they
  // show (and this preview) steady through the close fade.
  const convertShown = useLingering(convertTarget);
  const convertPreview = useConvertToFeederPreview(convertShown.value?.id ?? null, convertShown.value != null);
  // Puzzle awaiting a delete confirm (null = modal closed).
  const [deleteTarget, setDeleteTarget] = useState<Puzzle | null>(null);
  // Minimeta awaiting a remove-status confirm (null = modal closed).
  const [removeMinimetaTarget, setRemoveMinimetaTarget] = useState<Puzzle | null>(null);
  // Group awaiting a delete confirm (null = modal closed).
  const [deleteGroupTarget, setDeleteGroupTarget] = useState<BoardGroup | null>(null);
  // Arrange-menu Discord category actions (null = dialog closed).
  const [extractTarget, setExtractTarget] = useState<BoardGroup | null>(null);
  const [foldTarget, setFoldTarget] = useState<BoardGroup | null>(null);
  // A fold the server refused as overflowing: its dialog reopens asking "Fold anyway".
  const [foldOverflow, setFoldOverflow] = useState<{ groupId: number; destination: string } | null>(null);
  const [deleteAllPuzzles, setDeleteAllPuzzles] = useState(false);
  const deleteGroupShown = useLingering(deleteGroupTarget);
  // Group type change awaiting a confirm (null = modal closed).
  const [changeTypeConfirm, setChangeTypeConfirm] = useState<{ group: BoardGroup; type: string; message: string } | null>(null);
  // Card awaiting a make-target choice (null = modal closed).
  const [makeTarget, setMakeTarget] = useState<{ group: BoardGroup; puzzle: Puzzle } | null>(null);
  const isOrganiser = detail.hunt.can_manage;
  // Track every in-flight retag ourselves: React Query's single mutation only
  // exposes the latest call's variables, so concurrent retags would otherwise
  // grey out just one card.
  const [pendingIds, setPendingIds] = useState<Set<number>>(() => new Set());
  // Deferred drag action awaiting confirmation via ConfirmModal.
  // Over-fill question for a drop on a listed meta; `run` is the deferred drop.
  const [overfillConfirm, setOverfillConfirm] = useState<{ title: string; message: string; confirmLabel: string; run: () => void } | null>(null);
  const [dragConfirm, setDragConfirm] = useState<{ title: string; message: string; puzzleId: number; groupCode: string; mode: RetagMode } | null>(null);

  const boardViewportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!deleteGroupShown.value) setDeleteAllPuzzles(false);
  }, [deleteGroupShown.value]);

  const byId = useMemo(() => puzzlesById(detail.board), [detail.board]);

  // Columns left to right: Unassigned, Feeds Nothing, then the real groups.
  // Feeds Nothing only exists in the payload while some puzzle feeds nothing;
  // while a card is being dragged an empty one is shown as a drop target.
  const columns = useMemo(() => {
    const unassigned = detail.board.filter((g) => g.bucket === "unassigned");
    let nothing = detail.board.filter((g) => g.bucket === "feeds_nothing");
    const real = detail.board.filter((g) => g.bucket == null);
    if (nothing.length === 0 && active != null) nothing = [FEEDS_NOTHING_EMPTY];
    // With the Matching panel open beside the board, those two buckets live in the panel.
    return slideOutOpen ? real : [...unassigned, ...nothing, ...real];
  }, [detail.board, active, slideOutOpen]);

  const metas: MetaOption[] = useMemo(
    () =>
      detail.board
        .filter((g) => g.group_code != null)
        .map((g) => ({ code: g.group_code as string, name: g.name })),
    [detail.board],
  );

  // Derive the open picker's candidate list from the live puzzle object; if a
  // refresh empties the list while the picker is open, close it so a later
  // refresh that restores candidates doesn't spuriously re-open it.
  const groupsById = useMemo(
    () => new Map(detail.board.map((g) => [g.tag_group_id, { name: g.name, code: g.group_code }])),
    [detail.board],
  );
  const pickerPuzzle = pickerTarget ? byId.get(pickerTarget.puzzleId) ?? null : null;
  const pickerState = useMemo(() => {
    if (!pickerTarget || !pickerPuzzle) return null;
    if (pickerTarget.answerId != null) {
      // Per-answer: offer every group this answer is not already placed in.
      const ans = pickerPuzzle.answers.find((a) => a.id === pickerTarget.answerId);
      if (!ans) return null;
      const placedCodes = new Set(
        ans.placements.map((id) => groupsById.get(id)?.code).filter((c): c is string => c != null),
      );
      const targeted = answerTargetCodes(detail.board);
      const items = metas.filter((m) => targeted.has(m.code) && !placedCodes.has(m.code));
      return {
        ownTargetCode: null, selfFeeds: false, selfInforms: false,
        addable: items, moveable: items, items, mode: pickerTarget.mode, puzzleId: pickerPuzzle.id,
        answerId: pickerTarget.answerId,
      };
    }
    const c = pickerCandidates(pickerPuzzle, metas);
    const items = pickerTarget.mode === "move" ? c.moveable : c.addable;
    return { ...c, items, mode: pickerTarget.mode, puzzleId: pickerPuzzle.id, answerId: undefined as number | undefined };
  }, [pickerTarget, pickerPuzzle, metas, groupsById, detail.board]);

  useEffect(() => {
    if (pickerTarget && (!pickerState || pickerState.items.length === 0)) {
      setPickerTarget(null);
    }
  }, [pickerTarget, pickerState]);

  const { mutateAsync: retagAsync } = retag;
  const runRetag = useCallback(
    (puzzleId: number, groupCode: string, mode: RetagMode, edge?: EdgeType) => {
      setPendingIds((s) => new Set(s).add(puzzleId));
      // mutateAsync (not mutate + inline onSuccess/onError/onSettled): the inline
      // callback form is routed through a single #mutateOptions field shared by
      // every call on this one useMutation() instance, so firing several retags
      // back-to-back (e.g. dragging a few puzzles between metas quickly) makes
      // each new call overwrite the previous one's callbacks and detach its
      // observer — an earlier call's onSettled then never fires, leaving that
      // puzzle's card stuck greyed-out even though its request already
      // succeeded. mutateAsync's returned promise is tied to that call's own
      // mutation instance, so it resolves/rejects independently of any later
      // concurrent call.
      retagAsync({ puzzleId, metaCode: groupCode, mode, edge })
        .then((data) => {
          showSheetWarning(data);
        })
        .catch((err) => {
          notifyError(err);
        })
        .finally(() => {
          setPendingIds((s) => {
            const next = new Set(s);
            next.delete(puzzleId);
            return next;
          });
        });
    },
    [retagAsync],
  );

  const onOpenPicker = useCallback((puzzleId: number, mode: "add" | "move") => {
    setPickerTarget({ puzzleId, mode });
  }, []);

  const { mutateAsync: placeAsync } = placeAnswer;
  const runPlace = useCallback(
    (puzzleId: number, answerId: number, mode: "add" | "only" | "remove" | "clear", groupCode?: string) => {
      placeAsync({ puzzleId, answerId, groupCode, mode })
        .then((data) => showSheetWarning(data))
        .catch(notifyError);
    },
    [placeAsync],
  );
  const { mutateAsync: feedsNothingAsync } = feedsNothing;
  const runFeedsNothing = useCallback(
    (puzzleId: number, on: boolean, answerId: number | null) => {
      feedsNothingAsync({ puzzleId, on, answerId })
        .then((data) => showSheetWarning(data))
        .catch(notifyError);
    },
    [feedsNothingAsync],
  );
  const answerOps: AnswerOps = useMemo(
    () => ({
      groupsById,
      onOpenPicker: (puzzleId, answerId, mode) => setPickerTarget({ puzzleId, mode, answerId }),
      onRemoveFrom: (puzzleId, answerId, groupCode) => runPlace(puzzleId, answerId, "remove", groupCode),
      onFeedsNothing: runFeedsNothing,
    }),
    [groupsById, runPlace, runFeedsNothing],
  );

  // These take seconds (Discord channels, sheets) and nothing needs to wait
  // for them (user, 2026-12-02): each dialog closes on confirm and a toast of
  // its own follows the work (lib/progressToast), as creating a puzzle does.
  function runConvertToFeeder() {
    if (!convertTarget) return;
    const { id, name } = convertTarget;
    setConvertTarget(null);
    void trackInToast({
      pending: `Converting "${name}" to a feeder…`,
      run: () => convert.mutateAsync(id),
      done: (data) => {
        const orphans = data.orphaned ?? 0;
        return {
          message:
            orphans > 0
              ? `Converted "${name}" to a feeder — ${orphans} feeder${orphans === 1 ? "" : "s"} orphaned.`
              : `Converted "${name}" to a feeder.`,
        };
      },
      failed: (reason) => `Couldn't convert "${name}" to a feeder: ${reason}`,
    }).then(showSheetWarning);
  }

  function runDeletePuzzle() {
    if (!deleteTarget) return;
    const { id, name } = deleteTarget;
    setDeleteTarget(null);
    void trackInToast({
      pending: `Deleting "${name}"…`,
      run: () => deletePuzzleMut.mutateAsync(id),
      done: () => ({ message: `"${name}" permanently deleted.` }),
      failed: (reason) => `Couldn't delete "${name}": ${reason}`,
    }).then(showSheetWarning);
  }

  function runRemoveMinimeta() {
    if (!removeMinimetaTarget) return;
    const { id, name } = removeMinimetaTarget;
    setRemoveMinimetaTarget(null);
    void trackInToast({
      pending: `Removing minimeta "${name}"…`,
      run: () => removeMinimeta.mutateAsync(id),
      done: () => ({ message: `"${name}" is no longer a minimeta.` }),
      failed: (reason) => `Couldn't remove minimeta "${name}": ${reason}`,
    }).then(showSheetWarning);
  }

  const { mutate: makeMinimetaMutate } = makeMinimeta;
  const onMakeMinimeta = useCallback(
    (puzzleId: number) => {
      makeMinimetaMutate(puzzleId, { onError: notifyError });
    },
    [makeMinimetaMutate],
  );

  const { mutate: convertToMetaMutate } = convertToMeta;
  const onConvertToMeta = useCallback(
    (puzzleId: number) => {
      convertToMetaMutate(puzzleId, {
        onSuccess: (data) => {
          showSheetWarning(data);
          notifications.show({ message: "Converted to a metapuzzle.", color: "green" });
        },
        onError: notifyError,
      });
    },
    [convertToMetaMutate],
  );

  const { mutate: convertToCapstoneMutate } = convertToCapstone;
  const onConvertToCapstone = useCallback(
    (puzzleId: number) => {
      convertToCapstoneMutate(puzzleId, {
        onSuccess: (data) => {
          showSheetWarning(data);
          notifications.show({ message: "Converted to a capstone.", color: "green" });
        },
        onError: notifyError,
      });
    },
    [convertToCapstoneMutate],
  );

  const { mutate: convertToRunaroundMutate } = convertToRunaround;
  const onConvertToRunaround = useCallback(
    (puzzleId: number) => {
      convertToRunaroundMutate(puzzleId, {
        onSuccess: (data) => {
          showSheetWarning(data);
          notifications.show({ message: "Converted to a runaround.", color: "green" });
        },
        onError: notifyError,
      });
    },
    [convertToRunaroundMutate],
  );

  const { mutate: renameGroupMutate } = renameGroup;
  const onRenameGroup = useCallback(
    (tagGroupId: number, name: string) => {
      renameGroupMutate(
        { tagGroupId, name },
        {
          onSuccess: () =>
            notifications.show({ message: "Group renamed.", color: "green" }),
          onError: notifyError,
        },
      );
    },
    [renameGroupMutate],
  );

  const { mutate: changeTypeMutate } = changeType;
  // Groups whose type change is running (id -> new type), so their column shows it
  // and their menu is off until it finishes: the change can take a while (a new
  // sheet and channel), and a second click used to start it again.
  const [typeChanges, setTypeChanges] = useState<Record<number, string>>({});
  const runChangeType = useCallback(
    (group: BoardGroup, type: string) => {
      const id = group.tag_group_id;
      setTypeChanges((cur) => ({ ...cur, [id]: type }));
      changeTypeMutate(
        { tagGroupId: id, type },
        {
          onSettled: () =>
            setTypeChanges((cur) => {
              const { [id]: _done, ...rest } = cur;
              return rest;
            }),
          onSuccess: (data) => {
            showSheetWarning(data);
            notifications.show({ message: `"${group.name}" is now a ${type}.`, color: "green" });
          },
          onError: notifyError,
        },
      );
    },
    [changeTypeMutate],
  );

  const onChangeType = useCallback(
    (group: BoardGroup, type: string) => {
      const isTargeted = (group.target_puzzle_id ?? 0) > 0;
      if (isTargeted && type === "Group") {
        // The server deletes the metapuzzle only when it is the one the bot made
        // with the round, which needs a category of the group's own; a meta made
        // in place (own_category false) is always kept as an ordinary puzzle (G5).
        const fate = group.own_category
          ? "If its metapuzzle is the one the bot made with the group (named like the group, with no separate chat channel), this deletes that metapuzzle and its Google sheet and turns its channel into the group's general channel. Any other metapuzzle stays in the group as an ordinary puzzle, with its channel and sheet."
          : "Its metapuzzle stays in the group as an ordinary puzzle, with its channel and sheet.";
        setChangeTypeConfirm({
          group, type,
          message: `Convert "${group.name}" to a group? ${fate} Feeders remain but become pooled (untagged).`,
        });
      } else if (!isTargeted && type !== "Group") {
        setChangeTypeConfirm({
          group, type,
          message: `Convert "${group.name}" to a ${type}? This creates a metapuzzle (a new Google sheet and channel) for the group and replaces its chat channel.`,
        });
      } else {
        runChangeType(group, type);
      }
    },
    [runChangeType],
  );

  const onMakeTarget = useCallback(
    (group: BoardGroup, puzzle: Puzzle) => setMakeTarget({ group, puzzle }),
    [],
  );
  const { mutateAsync: makeTargetMutate } = makeGroupTarget;
  const runMakeTarget = useCallback(
    (group: BoardGroup, puzzle: Puzzle, choice: { type: string | null; oldTarget: OldTarget }) => {
      setMakeTarget(null);
      const kind = targetKind(choice.type ?? group.group_type) ?? "target";
      void trackInToast({
        pending: `Making "${puzzle.name}" the ${kind} of "${group.name}"…`,
        run: () =>
          makeTargetMutate({
            tagGroupId: group.tag_group_id, puzzleId: puzzle.id, type: choice.type,
            oldTarget: choice.oldTarget,
            // The target the modal showed, for the server's stale-choice check.
            expectedTargetId: (group.target_puzzle_id ?? 0) > 0 ? group.target_puzzle_id : null,
          }),
        done: (data) => ({ message: makeTargetToast(puzzle.name, group.name, kind, data).message }),
        failed: (reason, err) => {
          const outcome = makeTargetErrorOutcome(err instanceof ApiError ? err.slug : undefined, reason, group.name);
          // A changed target has its own wording; anything else needs saying what failed.
          return outcome.close
            ? outcome.message
            : `Couldn't make "${puzzle.name}" the ${kind} of "${group.name}": ${reason}`;
        },
      }).then((data) => {
        if (!data) return;
        showSheetWarning(data);
        const { deleteWarning } = makeTargetToast(puzzle.name, group.name, kind, data);
        if (deleteWarning) notifications.show({ message: deleteWarning, color: "yellow" });
      });
    },
    [makeTargetMutate],
  );

  const onConvertGroupToFeeder = useCallback((group: BoardGroup) => {
    // The group's OWN target — never the first `is_meta` member: is_meta means
    // "target of ANY group", so in a metameta that picks a foreign group's
    // target, and the modal then names one puzzle while converting another.
    const target = groupTarget(group);
    if (target) setConvertTarget(target); // reuses the existing convert-to-feeder modal + preview
  }, []);

  const onDeleteGroup = useCallback((group: BoardGroup) => {
    setDeleteGroupTarget(group);
  }, []);

  function runDeleteRound() {
    if (!deleteGroupTarget) return;
    const group = deleteGroupTarget;
    const keepPuzzles = !deleteAllPuzzles; // read now: closing the dialog resets the choice
    setDeleteGroupTarget(null);
    void trackInToast({
      pending: `Deleting group "${group.name}"…`,
      run: () => deleteRoundMut.mutateAsync({ group, keepPuzzles }),
      done: (data) =>
        data.failed_channels?.length
          ? {
              message: `Group "${group.name}" deleted; some channels couldn't be removed: ${data.failed_channels.join(", ")}`,
              color: "yellow",
              autoClose: 10000,
            }
          : { message: `Group "${group.name}" deleted.` },
      failed: (reason) => `Couldn't delete group "${group.name}": ${reason}`,
    });
  }

  function onDragStart(e: DragStartEvent) {
    if (e.active.data.current?.kind === "answer") {
      const pz = byId.get(e.active.data.current.puzzleId as number);
      setActive(null);
      setActiveAnswer(pz ? { puzzle: pz, answerId: e.active.data.current.answerId as number } : null);
      return;
    }
    const puzzleId = e.active.data.current?.puzzleId as number | undefined;
    setActive(puzzleId ? byId.get(puzzleId) ?? null : null);
  }

  function onDragEnd(e: DragEndEvent) {
    setActive(null);
    setActiveAnswer(null);
    // A chip drag moves one answer; the card's own handling below is untouched.
    if (e.active.data.current?.kind === "answer") {
      if (e.over == null) return;
      const pid = e.active.data.current.puzzleId as number;
      const aid = e.active.data.current.answerId as number;
      const ans = byId.get(pid)?.answers.find((a) => a.id === aid);
      if (!ans) return;
      const code = e.over.data.current?.groupCode as string | null | undefined;
      const action = chipDropAction(ans, e.active.data.current.columnId as number, {
        tagGroupId: e.over.data.current?.tagGroupId as number,
        groupCode: code ?? null,
        hasTarget: code != null && answerTargetCodes(detail.board).has(code),
        bucket: e.over.data.current?.bucket as BoardBucket | undefined,
      });
      if (action.kind === "clear") runPlace(pid, aid, "clear");
      else if (action.kind === "place") {
        const groupId = e.over.data.current?.tagGroupId as number;
        const op: PendingOp = { kind: "place", puzzleId: pid, answerId: aid, groupId, groupCode: action.groupCode, mode: "only" };
        askOverfill(groupId, op, ans.answer, () => runPlace(pid, aid, "only", action.groupCode));
      }
      return;
    }
    const puzzleId = e.active.data.current?.puzzleId as number | undefined;
    const sourceGroupCode = e.active.data.current?.sourceGroupCode as string | null | undefined;
    if (!puzzleId || e.over == null) return;
    const groupCode = e.over.data.current?.groupCode as string | null | undefined;
    const overBucket = e.over.data.current?.bucket as string | null | undefined;
    const sourceBucket = e.active.data.current?.sourceBucket as string | null | undefined;
    const p = byId.get(puzzleId);

    // Feeds Nothing column: flag the whole puzzle (a meta can't be flagged).
    if (overBucket === "feeds_nothing") {
      if (!p || sourceBucket === "feeds_nothing") return;
      if (p.is_meta) {
        notifications.show({ message: "A meta can't be marked as feeding nothing.", color: "yellow" });
        return;
      }
      if (!p.feeds_nothing) runFeedsNothing(puzzleId, true, null);
      return;
    }
    // Out of Feeds Nothing onto Unassigned: just clear the flag.
    if (overBucket === "unassigned" && sourceBucket === "feeds_nothing") {
      runFeedsNothing(puzzleId, false, null);
      return;
    }

    // Dropped on the Unassigned column (groupCode === null): clear all metas.
    if (groupCode == null) {
      if (!p) return;
      const currentMetas = p.rounds.filter((r) => r.group_code);
      if (currentMetas.length === 0) return; // already unassigned — no-op
      if (p.is_meta) {
        notifications.show({ message: "A meta can't be unassigned.", color: "yellow" });
        return;
      }
      const names = currentMetas.map((r) => r.name).join(", ");
      setDragConfirm({
        title: "Remove from all groups",
        message: `Remove "${p.name}" from all groups: ${names}?`,
        puzzleId,
        groupCode: "",
        mode: "clear",
      });
      return;
    }

    // Skip a no-op drop back onto the puzzle's current meta — otherwise every
    // drop fires a retag that moves the Discord channel (a PATCH /channels write).
    if (groupCode === sourceGroupCode) return;
    requestMove(puzzleId, groupCode);
  }

  // Shared "move" path for both a drag-drop and the card menu's "Move to
  // group…" picker: the server clears all of this puzzle's meta tags and
  // re-adds only the target, silently detaching it from any other metas — warn
  // first when that would actually lose memberships.
  const askOverfill = useCallback(
    (groupId: number, op: PendingOp, label: string, proceed: () => void) => {
      const puzzles = panelPuzzles(detail.board);
      const hit = overfillFor(detail.board, puzzles, groupId, op);
      if (!hit) {
        proceed();
        return;
      }
      setOverfillConfirm({ ...overfillPrompt(hit.meta, hit.before, label), run: proceed });
    },
    [detail.board],
  );

  // The existing "also in other groups" check, then the move itself.
  const confirmMove = useCallback(
    (p: Puzzle, groupCode: string) => {
      const puzzleId = p.id;
      if (!p.is_meta && p.rounds.filter((r) => r.group_code).length > 1) {
        const lost = p.rounds.filter((r) => r.group_code && r.group_code !== groupCode);
        const names = lost.map((r) => r.name).join(", ");
        setDragConfirm({
          title: "Move puzzle",
          message:
            `"${p.name}" is also in: ${names}. ` +
            `Moving it to a group removes it from those other groups. ` +
            `To keep it in multiple groups, use the ⋮ menu's "Add to group" instead. ` +
            `Move it anyway?`,
          puzzleId,
          groupCode,
          mode: "move",
        });
        return;
      }
      runRetag(puzzleId, groupCode, "move");
    },
    [runRetag],
  );

  const requestMove = useCallback(
    (puzzleId: number, groupCode: string) => {
      const p = byId.get(puzzleId);
      if (!p) return;
      const target = detail.board.find((g) => g.group_code === groupCode && g.bucket == null);
      if (target) {
        const op: PendingOp = { kind: "retag", puzzleId, groupId: target.tag_group_id, groupCode, mode: "move" };
        askOverfill(target.tag_group_id, op, p.name, () => confirmMove(p, groupCode));
        return;
      }
      confirmMove(p, groupCode);
    },
    [byId, detail.board, askOverfill, confirmMove],
  );

  return (
    <Box>
      {isNarrow ? (
        <SegmentedControl
          mb="xs"
          value={narrowTab}
          onChange={(v) => setNarrowTab(v as "matching" | "board")}
          data={[{ value: "matching", label: "Matching" }, { value: "board", label: "Board" }]}
        />
      ) : (
        <Button variant="default" size="xs" mb="xs" onClick={toggleMatching} aria-expanded={matchingOpen}>
          {`Matching ${matchingOpen ? "◂" : "▸"} ${totals.unassigned} unassigned · ${totals.stillNeeded} needed`}
        </Button>
      )}
      {narrowMatching && <MatchingPanel detail={detail} uid={uid} layout="phone" />}
      <Box style={{ display: narrowMatching ? "none" : "flex", alignItems: "flex-start", gap: 12 }}>
        <Transition mounted={slideOutOpen} transition="slide-right" duration={150}>
          {(styles) => (
            <Box style={{ ...styles, width: 760, flexShrink: 0, border: "1px solid var(--mantine-color-gray-3)", borderRadius: 4 }}>
              <MatchingPanel detail={detail} uid={uid} layout="desktop" />
            </Box>
          )}
        </Transition>
        <Box style={{ flex: 1, minWidth: 0 }}>
      <Text size="sm" c="dimmed" mb="xs">
        Drag a puzzle onto a group to reassign it (its Discord channel moves too when it will feed that group's meta){slideOutOpen
          ? ". "
          : ", or onto Unassigned Feeders to remove it from all groups. "}Use the ⋮ menu on a card to add it to an additional group, move it without dragging, or remove it from just one.
      </Text>
      <DndContext sensors={sensors} onDragStart={onDragStart} onDragEnd={onDragEnd}>
        {/* Its own scrollbar hidden: BoardHorizontalScrollbar below is the one
            sideways bar (sticky to the window bottom); showing both stacked two
            bars at the foot of the board. Wheel / trackpad scrolling still works. */}
        <ScrollArea
          type="never"
          viewportRef={boardViewportRef}
        >
          <Group align="flex-start" wrap="nowrap" gap="sm" pb="sm">
            {columns.map((group) => (
              <Column
                key={group.tag_group_id}
                group={group}
                metas={metas}
                pendingIds={pendingIds}
                isOrganiser={isOrganiser}
                onRetag={runRetag}
                onOpenPicker={onOpenPicker}
                onPendingAction={setCardConfirm}
                onDeletePuzzle={setDeleteTarget}
                onMakeMinimeta={onMakeMinimeta}
                onRemoveMinimeta={setRemoveMinimetaTarget}
                onConvertToMeta={onConvertToMeta}
                onConvertToCapstone={onConvertToCapstone}
                onConvertToRunaround={onConvertToRunaround}
                onMakeTarget={onMakeTarget}
                answerOps={answerOps}
                onRenameGroup={onRenameGroup}
                onChangeType={onChangeType}
                convertingTo={typeChanges[group.tag_group_id]}
                onConvertGroupToFeeder={onConvertGroupToFeeder}
                onExtractCategory={setExtractTarget}
                onFoldCategory={setFoldTarget}
                onDeleteGroup={onDeleteGroup}
              />
            ))}
          </Group>
        </ScrollArea>
        <BoardHorizontalScrollbar viewportRef={boardViewportRef} board={detail.board} />
        <DragOverlay>
          {activeAnswer ? (
            <Card withBorder padding="xs" radius="sm" style={{ cursor: "grabbing" }}>
              <Text size="xs" ff="monospace" fw={600}>
                {activeAnswer.puzzle.answers.find((a) => a.id === activeAnswer.answerId)?.answer}
              </Text>
            </Card>
          ) : active ? (
            <Card withBorder padding="xs" radius="sm" style={{ cursor: "grabbing" }}>
              <Text size="sm" fw={active.is_meta ? 600 : 400}>
                {active.name}
              </Text>
            </Card>
          ) : null}
        </DragOverlay>
      </DndContext>
        </Box>
      </Box>

      <Lingering value={pickerState && pickerState.items.length > 0 ? pickerState : null}>
        {(picker, opened) => (
          <AddToGroupPicker
            mode={picker.mode}
            opened={opened}
            onClose={() => setPickerTarget(null)}
            puzzleId={picker.puzzleId}
            items={picker.items}
            ownTargetCode={picker.mode === "add" ? picker.ownTargetCode : null}
            selfFeeds={picker.mode === "add" ? picker.selfFeeds : false}
            selfInforms={picker.mode === "add" ? picker.selfInforms : false}
            onRetag={
              picker.answerId != null
                ? (id, groupCode) =>
                    runPlace(id, picker.answerId!, picker.mode === "move" ? "only" : "add", groupCode)
                : picker.mode === "move"
                  ? (id, groupCode) => requestMove(id, groupCode)
                  : runRetag
            }
          />
        )}
      </Lingering>

      <Lingering value={cardConfirm}>
        {(action, opened) => (
          <ConfirmModal
            opened={opened}
            onClose={() => setCardConfirm(null)}
            onConfirm={() => {
              action.onConfirm();
              setCardConfirm(null);
            }}
            title={action.title}
            message={action.message}
            confirmLabel="Confirm"
            confirmColor="grape"
          />
        )}
      </Lingering>

      {convertShown.value && (
        <TypedConfirmModal
          opened={convertShown.opened}
          onClose={() => setConvertTarget(null)}
          onConfirm={runConvertToFeeder}
          title={`Convert "${convertShown.value.name}" to a feeder`}
          confirmPhrase={convertShown.value.name}
          confirmLabel="Convert to feeder"
        >
          <Text size="sm">
            This deletes the metapuzzle&rsquo;s group and demotes it to an ordinary feeder.
            Its Google sheet is restructured back to a plain puzzle.
          </Text>
          {convertPreview.isLoading ? (
            <Group gap={6}>
              <Loader size="xs" />
              <Text size="sm" c="dimmed">
                Checking which feeders would be orphaned&hellip;
              </Text>
            </Group>
          ) : convertPreview.data && convertPreview.data.orphan_count > 0 ? (
            <Text size="sm" c="red">
              ⚠️ {convertPreview.data.orphan_count} feeder
              {convertPreview.data.orphan_count === 1 ? "" : "s"} tagged to this meta will be{" "}
              <b>orphaned</b> (unassigned from any meta):{" "}
              {convertPreview.data.orphan_feeders.map((f) => f.name).join(", ")}.
            </Text>
          ) : (
            <Text size="sm" c="dimmed">
              No feeders are tagged to this meta — nothing will be orphaned.
            </Text>
          )}
        </TypedConfirmModal>
      )}

      <Lingering value={deleteTarget}>
        {(target, opened) => (
          <TypedConfirmModal
            opened={opened}
            onClose={() => setDeleteTarget(null)}
            onConfirm={runDeletePuzzle}
            title={`Delete "${target.name}"`}
            confirmPhrase={target.name}
            confirmLabel="Delete puzzle"
          >
            <Text size="sm" c="red">
              ⚠️ This permanently deletes the puzzle&rsquo;s Discord channel and Google sheet tab.
              This cannot be undone.
            </Text>
          </TypedConfirmModal>
        )}
      </Lingering>

      <Lingering value={removeMinimetaTarget}>
        {(target, opened) => (
          <TypedConfirmModal
            opened={opened}
            onClose={() => setRemoveMinimetaTarget(null)}
            onConfirm={runRemoveMinimeta}
            title={`Remove minimeta "${target.name}"`}
            confirmPhrase={target.name}
            confirmLabel="Remove minimeta"
          >
            <Text size="sm" c="red">
              ⚠️ This deletes every mini-puzzle under &ldquo;{target.name}&rdquo; —
              each one&rsquo;s Discord thread and Google sheet tab — and reverts this puzzle to an
              ordinary puzzle. This cannot be undone.
            </Text>
          </TypedConfirmModal>
        )}
      </Lingering>

      <Lingering value={overfillConfirm}>
        {(ask, opened) => (
          <ConfirmModal
            opened={opened}
            onClose={() => setOverfillConfirm(null)}
            onConfirm={() => {
              ask.run();
              setOverfillConfirm(null);
            }}
            title={ask.title}
            message={ask.message}
            confirmLabel={ask.confirmLabel}
            confirmColor="blue"
          />
        )}
      </Lingering>

      <Lingering value={dragConfirm}>
        {(move, opened) => (
          <ConfirmModal
            opened={opened}
            onClose={() => setDragConfirm(null)}
            onConfirm={() => {
              runRetag(move.puzzleId, move.groupCode, move.mode);
              setDragConfirm(null);
            }}
            title={move.title}
            message={move.message}
            confirmLabel="Move"
            confirmColor="blue"
          />
        )}
      </Lingering>

      <Lingering value={changeTypeConfirm}>
        {(change, opened) => (
          <ConfirmModal
            opened={opened}
            onClose={() => setChangeTypeConfirm(null)}
            onConfirm={() => {
              runChangeType(change.group, change.type);
              setChangeTypeConfirm(null);
            }}
            title={`Change type to ${change.type}`}
            message={change.message}
            confirmLabel="Change type"
            confirmColor="grape"
          />
        )}
      </Lingering>

      <Lingering value={makeTarget}>
        {(mt, opened) => (
          <MakeTargetModal
            group={mt.group}
            puzzle={mt.puzzle}
            opened={opened}
            onClose={() => setMakeTarget(null)}
            onConfirm={(choice) => runMakeTarget(mt.group, mt.puzzle, choice)}
          />
        )}
      </Lingering>

      {deleteGroupShown.value && (
        <DeleteRoundModal
          opened={deleteGroupShown.opened}
          onClose={() => setDeleteGroupTarget(null)}
          onConfirm={runDeleteRound}
          group={deleteGroupShown.value}
          deleteAllPuzzles={deleteAllPuzzles}
          onDeleteAllPuzzlesChange={setDeleteAllPuzzles}
        />
      )}

      <Lingering value={extractTarget}>
        {(group, opened) => (
          <ExtractCategoryModal group={group} opened={opened} uid={uid} onClose={() => setExtractTarget(null)} />
        )}
      </Lingering>
      <Lingering value={foldTarget}>
        {(group, opened) => (
          <FoldCategoryModal
            // Remount on a refusal, so the dialog starts on the refused destination.
            key={`${group.tag_group_id}:${foldOverflow?.destination ?? ""}`}
            group={group}
            opened={opened}
            groups={detail.board}
            uid={uid}
            onClose={() => {
              setFoldTarget(null);
              setFoldOverflow(null);
            }}
            overflowDestination={
              foldOverflow?.groupId === group.tag_group_id ? foldOverflow.destination : null
            }
            onOverflow={(destination) => {
              setFoldOverflow({ groupId: group.tag_group_id, destination });
              // Leaves another fold dialog alone if one has been opened since.
              setFoldTarget((open) => open ?? group);
            }}
          />
        )}
      </Lingering>
    </Box>
  );
});
