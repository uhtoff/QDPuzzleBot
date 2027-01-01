import { Fragment, memo, useCallback, useEffect, useMemo, useState } from "react";
import { useMiniExpansion } from "../hooks/useMiniExpansion";
import { useLingering } from "../hooks/useLingering";
import { useStackedRows } from "../hooks/useStackedRows";
import "./PuzzleTable.css";
import { useClipboard, useDisclosure } from "@mantine/hooks";
import {
  Accordion,
  ActionIcon,
  Badge,
  Box,
  Group,
  Table,
  Text,
  Tooltip,
} from "@mantine/core";
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconBrowserPlus,
  IconCopy,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { notifications } from "@mantine/notifications";
import type { BoardGroup as BoardGroupType, HuntDetail, Puzzle } from "../types";
import type { LiveActivity } from "../hooks/useActivityFeed";
import {
  useDeleteRound,
  useRebuildRollup,
  useRollupAnswers,
  useSetGroupPriority,
  useUpdatePuzzle,
} from "../api";
import { DeleteRoundModal } from "./DeleteRoundModal";
import { PuzzleLinks } from "./PuzzleLinks";
import { VoiceBadge } from "./VoiceBadge";
import { PresenceBadge } from "./PresenceBadge";
import { puzzlePresenceCount, type LivePresence } from "../lib/presence";
import { puzzleVoiceCount, voiceRowBg, type LiveVoice } from "../lib/voice";
import { MetaBadge, getKind, kindAccentVar } from "./MetaBadge";
import { MiniCountBadge } from "./MiniCountBadge";
import { headerProgress, type MiniBadges } from "../lib/matching";
import { MiniPuzzlePanel } from "./MiniPuzzlePanel";
import { PriorityCell, StatusCell } from "./PuzzleEditCells";
import { PuzzleRowActionButtons, PuzzleRowActions } from "./PuzzleRowActions";
import { formatPriority, formatStatus, notifyError, priorityBadgeProps, relativeTime, sortPuzzles, statusBadgeProps } from "../util";
import { trackInToast } from "../lib/progressToast";
import { extensionSupports, openRound } from "../lib/extension";
import { ownSheetUrls } from "../lib/sheetMode";
import { groupTarget } from "../lib/groupTarget";
import { GroupFileLink } from "./GroupFile";
import { greyedAnswerIds, isRealGroup } from "../lib/placements";
import { latestActivity } from "../lib/sparkline";
import type { PuzzleSort } from "../lib/puzzleSort";
import { ActivitySparkline } from "./ActivitySparkline";

interface Props {
  group: BoardGroupType;
  detail: HuntDetail;
  /** The mini badge numbers, computed once by the board (HuntBoard), not per column. */
  badges: MiniBadges;
  live: Record<string, LiveActivity>;
  voice: LiveVoice;
  presence: LivePresence;
  isOpen: boolean;
  isNarrow: boolean;
  onSolve: (puzzle: Puzzle) => void;
  onOpenNotes: (puzzle: Puzzle) => void;
  onOpenChat: (puzzle: Puzzle) => void;
  /** The rows to show while filtering (default: all). Only the rows: the
   *  header's counts and "Open round as a tab group" still cover the whole group. */
  rows?: Puzzle[];
  /** The By group view's sort; the target puzzle stays on top whatever it is. */
  sort: PuzzleSort;
}

interface RowProps {
  puzzle: Puzzle;
  /** The group this row is listed under, for greying answers placed elsewhere. */
  groupId: number;
  /** That group's target puzzle (0: a plain group, whose unplaced answers are at home). */
  groupTargetId: number | null;
  bucket: BoardGroupType["bucket"];
  /** Alternates per puzzle (see PuzzleTable.css). */
  striped: boolean;
  isNarrow: boolean;
  /** Phone width: the name takes the row's whole width, with the links and
   *  actions on a line beneath (beside them it wrapped a few letters a line). */
  stacked: boolean;
  editable: boolean;
  huntUid: string;
  liveAt: string | undefined;
  voiceCount: number;
  /** The mini badge's numbers, plain so the memoised row's props hold still (zeros: no minis). */
  miniSolved: number;
  miniTotal: number;
  miniFeeders: number;
  presenceCount: number;
  minisExpanded: boolean;
  onToggleMinis: (puzzleId: number) => void;
  onStatusChange: (puzzleId: number, status: string) => void;
  onSolve: (puzzle: Puzzle) => void;
  onOpenNotes: (puzzle: Puzzle) => void;
  onOpenChat: (puzzle: Puzzle) => void;
}

/** A puzzle's answer text. A multi-answer puzzle shows its answers slash-joined,
 *  each one not placed on this group greyed; anything else is the plain solution. */
function AnswerText({
  puzzle, groupId, groupTargetId, bucket, fallback,
}: { puzzle: Puzzle; groupId: number; groupTargetId: number | null; bucket: RowProps["bucket"]; fallback: string }) {
  if (puzzle.answers.length < 2) return <>{puzzle.solution || fallback}</>;
  const greyed = greyedAnswerIds(puzzle.answers, { tag_group_id: groupId, bucket, target_puzzle_id: groupTargetId });
  return (
    <>
      {[...puzzle.answers]
        .sort((a, b) => a.position - b.position)
        .map((a, i) => (
          <Fragment key={a.id}>
            {i > 0 && " / "}
            <span style={greyed.has(a.id) ? { opacity: 0.45 } : undefined}>{a.answer}</span>
          </Fragment>
        ))}
    </>
  );
}

const BoardPuzzleRow = memo(function BoardPuzzleRow({
  puzzle: p,
  groupId,
  groupTargetId,
  bucket,
  striped,
  isNarrow,
  stacked,
  editable,
  huntUid,
  liveAt,
  voiceCount,
  miniSolved,
  miniTotal,
  miniFeeders,
  presenceCount,
  minisExpanded,
  onToggleMinis,
  onStatusChange,
  onSolve,
  onOpenNotes,
  onOpenChat,
}: RowProps) {
  const handleStatusChange = useCallback(
    (status: string) => onStatusChange(p.id, status),
    [onStatusChange, p.id],
  );
  const bandProps = p.is_minimeta
    ? { onClick: () => onToggleMinis(p.id), style: { cursor: "pointer" as const } }
    : {};
  const rowKind = getKind(p);
  const activityText = relativeTime(
    latestActivity(liveAt, p.last_activity?.at, p.activity?.last_sheet_edit_at),
  );

  return (
    <Fragment>
      <Table.Tr
        bg={voiceRowBg(p.solved, voiceCount)}
        className={striped ? "puzzle-row-striped" : undefined}
        data-solved={p.solved || undefined}
        data-open={!p.solved || undefined}
      >
        {/* Kind strip — both layouts */}
        <Table.Td w={4} p={0} style={{ backgroundColor: rowKind ? kindAccentVar(rowKind) : undefined }} />
        {stacked ? (
          <Table.Td>
            {/* Phone layout: title (+solution) over links ... actions */}
            <Group gap={6} wrap="wrap" {...bandProps}>
              <Text className="puzzle-name" fw={p.is_meta ? 600 : 400}>{p.name}</Text>
              <MiniCountBadge solved={miniSolved} total={miniTotal} feeders={miniFeeders} />
              <VoiceBadge count={voiceCount} />
              <PresenceBadge count={presenceCount} />
            </Group>
            {(p.answers.length > 0 || !!p.solution) && (
              <Text ff="monospace" size="xs" fw={p.solved ? 600 : 400} c={p.solved ? undefined : "dimmed"} mt={2}>
                <AnswerText puzzle={p} groupId={groupId} groupTargetId={groupTargetId} bucket={bucket} fallback="" />
              </Text>
            )}
            <Group justify="space-between" wrap="nowrap" mt={4}>
              <PuzzleLinks puzzle={p} onOpenChat={onOpenChat} />
              <PuzzleRowActionButtons
                puzzle={p}
                editable={editable}
                onSolve={onSolve}
                onUnsolve={onSolve}
                onOpenNotes={onOpenNotes}
                huntUid={huntUid}
              />
            </Group>
          </Table.Td>
        ) : isNarrow ? (
          <>
            {/* Compact layout: links | title+solution | actions */}
            <Table.Td w={92}>
              <PuzzleLinks puzzle={p} onOpenChat={onOpenChat} />
            </Table.Td>
            <Table.Td {...bandProps}>
              <Group gap={6} wrap="nowrap">
                <Text className="puzzle-name" fw={p.is_meta ? 600 : 400}>{p.name}</Text>
                <MiniCountBadge solved={miniSolved} total={miniTotal} feeders={miniFeeders} />
                <VoiceBadge count={voiceCount} />
                <PresenceBadge count={presenceCount} />
              </Group>
              <Text ff="monospace" size="xs" fw={p.solved ? 600 : 400} c={p.solved ? undefined : "dimmed"} mt={2}>
                <AnswerText puzzle={p} groupId={groupId} groupTargetId={groupTargetId} bucket={bucket} fallback="—" />
              </Text>
            </Table.Td>
            <PuzzleRowActions
              puzzle={p}
              editable={editable}
              onSolve={onSolve}
              onUnsolve={onSolve}
              onOpenNotes={onOpenNotes}
              huntUid={huntUid}
              tdWidth={80}
            />
          </>
        ) : (
          <>
            {/* Wide layout: all original columns */}
            <Table.Td w={110}>
              <PuzzleLinks puzzle={p} onOpenChat={onOpenChat} />
            </Table.Td>
            <Table.Td {...bandProps}>
              <Group gap={6}>
                <MetaBadge puzzle={p} />
                <Text className="puzzle-name" fw={p.is_meta ? 600 : 400}>{p.name}</Text>
                <MiniCountBadge solved={miniSolved} total={miniTotal} feeders={miniFeeders} />
                <VoiceBadge count={voiceCount} />
                <PresenceBadge count={presenceCount} />
              </Group>
            </Table.Td>
            <Table.Td {...bandProps}>
              <Text ff="monospace" size="sm" fw={600}>
                <AnswerText puzzle={p} groupId={groupId} groupTargetId={groupTargetId} bucket={bucket} fallback="" />
              </Text>
            </Table.Td>
            <Table.Td w={150}>
              {editable ? (
                <StatusCell
                  value={p.status}
                  solved={p.solved}
                  onChange={handleStatusChange}
                />
              ) : (
                p.status && (
                  <Badge {...statusBadgeProps(p.status)}>
                    {formatStatus(p.status)}
                  </Badge>
                )
              )}
            </Table.Td>
            <Table.Td w={160}>
              <Group gap={6} wrap="nowrap">
                <ActivitySparkline activity={p.activity} />
                <Text size="xs" c="dimmed">
                  {activityText}
                </Text>
              </Group>
            </Table.Td>
            <PuzzleRowActions
              puzzle={p}
              editable={editable}
              onSolve={onSolve}
              onUnsolve={onSolve}
              onOpenNotes={onOpenNotes}
              huntUid={huntUid}
              tdWidth={76}
            />
          </>
        )}
      </Table.Tr>
      {p.is_minimeta && minisExpanded && (
        <Table.Tr>
          <Table.Td colSpan={99} p={0}>
            <MiniPuzzlePanel
              parentId={p.id}
              minis={p.mini_puzzles}
              uid={huntUid}
              onOpen={onOpenNotes}
            />
          </Table.Td>
        </Table.Tr>
      )}
    </Fragment>
  );
});

export const BoardGroup = memo(function BoardGroup({
  group,
  detail,
  badges,
  live,
  voice,
  presence,
  isOpen,
  isNarrow,
  onSolve,
  onOpenNotes,
  onOpenChat,
  rows,
  sort,
}: Props) {
  const solvedAll = group.target_solved;
  const progress = headerProgress(group);
  const stacked = useStackedRows();
  const editable = !detail.hunt.archived;
  const isOrganiser = detail.hunt.can_manage;
  const { expandedMinis, toggleMinis } = useMiniExpansion();
  // Aggregated answers reveal
  const [answersOpened, { open: openAnswers, close }] = useDisclosure(false);
  const clipboard = useClipboard();
  const isMeta = !!group.group_code;
  const answersQuery = useRollupAnswers(group.tag_group_id, answersOpened && isMeta);
  const updateMut = useUpdatePuzzle(detail.hunt.uid);
  const rebuildMut = useRebuildRollup(detail.hunt.uid);
  const deleteRoundMut = useDeleteRound(detail.hunt.uid);
  const [deleteRoundOpen, setDeleteRoundOpen] = useState(false);
  const [deleteAllPuzzles, setDeleteAllPuzzles] = useState(false);
  // Mounted only while in use, but kept through its close fade.
  const deleteModal = useLingering(deleteRoundOpen ? true : null);
  const deleteMounted = deleteModal.value != null;
  // Rows are skipped while the group is collapsed, but must outlive the
  // Accordion's collapse animation or it shrinks an already-empty panel.
  const showRows = useLingering(isOpen ? true : null, 250).value != null;
  // A plain group / Unassigned Feeders has no target, so no kind bar — only a
  // group with a target (meta/capstone/metameta/runaround) carries one, in the
  // target puzzle's own kind colour. Mirrors the Arrange board's group lines.
  const targetPuzzle = groupTarget(group);
  const groupKind = targetPuzzle ? getKind(targetPuzzle) : null;

  // Reset the scope choice once the modal has gone, so a reopen (this round
  // or another) starts from "keep" rather than a stale "all" selection.
  useEffect(() => {
    if (!deleteMounted) setDeleteAllPuzzles(false);
  }, [deleteMounted]);

  const { mutate: updateMutate } = updateMut;
  const onStatusChange = useCallback(
    (puzzleId: number, status: string) =>
      updateMutate({ puzzleId, patch: { status } }, { onError: notifyError }),
    [updateMutate],
  );

  const { mutate: priorityMutate } = useSetGroupPriority(detail.hunt.uid);
  const onPriorityChange = useCallback(
    (priority: string) => priorityMutate({ groupId: group.tag_group_id, priority }, { onError: notifyError }),
    [priorityMutate, group.tag_group_id],
  );

  // The live feed only matters to the Activity sort; other sorts don't re-run on each message.
  const sortLive = sort?.column === "activity" ? live : undefined;
  const sortedRows = useMemo(
    () => (showRows ? sortPuzzles(rows ?? group.puzzles, group.group_code, sort, sortLive) : []),
    [showRows, rows, group.puzzles, group.group_code, sort, sortLive],
  );

  function rebuild() {
    rebuildMut.mutate(group.tag_group_id, {
      onSuccess: (data) =>
        notifications.show(
          data.ok
            ? { message: `Rebuilt "${group.name}" sheet`, color: "green" }
            : { message: data.error || "Rebuild failed", color: "red" }
        ),
      onError: notifyError,
    });
  }

  // Closes on confirm; a toast follows the delete (lib/progressToast).
  function runDeleteRound() {
    const keepPuzzles = !deleteAllPuzzles; // read now: closing the dialog resets the choice
    setDeleteRoundOpen(false);
    void trackInToast({
      pending: `Deleting group "${group.name}"…`,
      run: () => deleteRoundMut.mutateAsync({ group, keepPuzzles }),
      done: (data) =>
        data.failed_channels && data.failed_channels.length > 0
          ? {
              message: `Group "${group.name}" deleted. Could not delete/relocate channels for: ${data.failed_channels.join(", ")}.`,
              color: "yellow",
              autoClose: 10000,
            }
          : { message: `Group "${group.name}" permanently deleted.` },
      failed: (reason) => `Couldn't delete group "${group.name}": ${reason}`,
    });
  }

  function copyAnswers() {
    if (!answersQuery.data) return;
    const answerRows = answersQuery.data.answers
      .filter((a) => a.solution && a.solution.trim().length > 0)
      .map((a) => `${a.name}\t${a.solution}`);
    if (answerRows.length === 0) {
      notifications.show({ message: "No solved answers to copy", color: "yellow" });
      return;
    }
    clipboard.copy(answerRows.join("\n"));
    notifications.show({ message: `Copied ${answerRows.length} answers`, color: "green" });
  }

  return (
    <Accordion.Item
      value={String(group.tag_group_id)}
      style={{
        // Same full-height kind line as an Arrange group Paper: on the whole
        // accordion item, so it runs down the expanded puzzle list too — not
        // just a header-row stub.
        borderLeft: groupKind ? `4px solid ${kindAccentVar(groupKind)}` : undefined,
      }}
    >
      <Box style={{ display: "flex", alignItems: "center" }}>
        <Accordion.Control
          style={{ flex: 1 }}
          data-solved-group={solvedAll || undefined}
        >
          <Group gap="sm">
            <Text className="puzzle-name" fw={600}>{group.name}</Text>
            {group.group_code && (
              <Badge variant="light" color="grape" size="sm">
                {group.group_code}
              </Badge>
            )}
            {group.target_solved && group.target_solution && (
              <Badge color="green" variant="filled" size="sm">
                {group.target_solution}
              </Badge>
            )}
            {group.rollup_stale && (
              <Tooltip label={group.rollup_error || "This meta's sheet is out of date"} multiline maw={320}>
                <Badge color="red" variant="light" size="sm" leftSection={<IconAlertTriangle size={12} />}>
                  sheet stale
                </Badge>
              </Tooltip>
            )}
            <Text c="dimmed" size="sm">
              {progress.count} {progress.noun}
            </Text>
          </Group>
        </Accordion.Control>
        {/* Beside the heading, not in it: that is a button, and this opens a menu. */}
        {group.priority && (
          <Box mr="sm" style={{ flexShrink: 0 }} data-testid="group-priority">
            {editable ? (
              <PriorityCell value={group.priority} info={group.priority_info} onChange={onPriorityChange} />
            ) : (
              <Badge {...priorityBadgeProps(group.priority)}>{formatPriority(group.priority)}</Badge>
            )}
          </Box>
        )}
        {group.rollup_stale && editable && detail.hunt.can_manage && (
          <ActionIcon
            variant="subtle"
            color="red"
            mr="sm"
            loading={rebuildMut.isPending}
            onClick={(e) => {
              e.stopPropagation();
              rebuild();
            }}
            data-tip="Rebuild this meta sheet"
            aria-label="Rebuild meta sheet"
          >
            <IconRefresh size={16} />
          </ActionIcon>
        )}
        <GroupFileLink group={group} compact={isNarrow} />
        {/* Extension: open every puzzle sheet of this round as a named tab group */}
        {extensionSupports("openRound") && ownSheetUrls(group.puzzles, detail.hunt).length > 0 && (
          <ActionIcon
            variant="subtle"
            color="gray"
            mr="sm"
            onClick={(e) => {
              e.stopPropagation();
              openRound(group.name, ownSheetUrls(group.puzzles, detail.hunt));
            }}
            data-tip="Open group as a tab group"
            aria-label="Open group as a tab group"
          >
            <IconBrowserPlus size={16} />
          </ActionIcon>
        )}
        {/* M7.5 aggregated answers toggle (only for meta rounds) */}
        {isMeta && (
          <ActionIcon
            variant="subtle"
            color="gray"
            mr="sm"
            onClick={(e) => {
              e.stopPropagation();
              answersOpened ? close() : openAnswers();
            }}
            data-tip={answersOpened ? "Hide aggregated answers" : "View aggregated answers"}
            aria-label={answersOpened ? "Hide aggregated answers" : "View aggregated answers"}
          >
            <IconCopy size={16} />
          </ActionIcon>
        )}
        {/* Delete round button — organiser only, non-archived, real rounds only */}
        {isRealGroup(group) && isOrganiser && editable && (
          <ActionIcon
            variant="subtle"
            color="gray"
            className="row-act"
            data-tone="red"
            mr="sm"
            onClick={(e) => {
              e.stopPropagation();
              setDeleteRoundOpen(true);
            }}
            data-tip="Delete this group…"
            aria-label="Delete group"
          >
            <IconTrash size={16} />
          </ActionIcon>
        )}
      </Box>
      <Accordion.Panel>
        {showRows && (
          <>
            <Table highlightOnHover>
              <Table.Tbody>
                {sortedRows.map((p, i) => (
                  <BoardPuzzleRow
                    striped={i % 2 === 0}
                    key={`${group.tag_group_id}-${p.id}`}
                    puzzle={p}
                    groupId={group.tag_group_id}
                    groupTargetId={group.target_puzzle_id}
                    bucket={group.bucket}
                    isNarrow={isNarrow}
                    stacked={stacked}
                    editable={editable}
                    huntUid={detail.hunt.uid}
                    liveAt={p.channel_id ? live[p.channel_id]?.at : undefined}
                    voiceCount={puzzleVoiceCount(p, voice)}
                    miniSolved={badges.get(p.id)?.solved ?? 0}
                    miniTotal={badges.get(p.id)?.total ?? 0}
                    miniFeeders={badges.get(p.id)?.feeders ?? 0}
                    presenceCount={puzzlePresenceCount(p, presence)}
                    minisExpanded={expandedMinis.has(p.id)}
                    onToggleMinis={toggleMinis}
                    onStatusChange={onStatusChange}
                    onSolve={onSolve}
                    onOpenNotes={onOpenNotes}
                    onOpenChat={onOpenChat}
                  />
                ))}
              </Table.Tbody>
            </Table>

            {/* M7.5 aggregated answers panel (only for meta rounds) */}
            {isMeta && answersOpened && (
              <Box mt="sm" p="sm" style={{ backgroundColor: "var(--mantine-color-gray-light)", borderRadius: "md" }}>
                <Group justify="space-between" mb="xs">
                  <Text size="sm" fw={600}>
                    Aggregated answers
                    {answersQuery.data && (
                      <Text component="span" c="dimmed" fw={400} ml="xs">
                        mode: {answersQuery.data.mode} · {answersQuery.data.answers.length} answers
                      </Text>
                    )}
                  </Text>
                  <ActionIcon
                    variant="light"
                    color="blue"
                    onClick={copyAnswers}
                    disabled={!answersQuery.data}
                    data-tip="Copy to clipboard"
                    aria-label="Copy answers"
                  >
                    {clipboard.copied ? <IconCircleCheck size={14} /> : <IconCopy size={14} />}
                  </ActionIcon>
                </Group>
                {answersQuery.data && (
                  <Table>
                    <Table.Tbody>
                      {answersQuery.data.answers.map((a) => (
                        <Table.Tr key={a.name}>
                          <Table.Td><Text size="xs" fw={500}>{a.name}</Text></Table.Td>
                          <Table.Td><Text ff="monospace" size="xs">{a.solution || ""}</Text></Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                )}
              </Box>
            )}
          </>
        )}
      </Accordion.Panel>

      {deleteMounted && (
        <DeleteRoundModal
          opened={deleteModal.opened}
          onClose={() => setDeleteRoundOpen(false)}
          onConfirm={runDeleteRound}
          group={group}
          deleteAllPuzzles={deleteAllPuzzles}
          onDeleteAllPuzzlesChange={setDeleteAllPuzzles}
        />
      )}
    </Accordion.Item>
  );
});
