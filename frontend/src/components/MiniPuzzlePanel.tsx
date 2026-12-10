import { useEffect, useState } from "react";
import { useStackedRows } from "../hooks/useStackedRows";
import { ActionIcon, Badge, Box, Button, Group, Stack, Text, TextInput, Tooltip } from "@mantine/core";
import { IconCheck, IconEdit, IconPencil, IconTrash, IconX } from "@tabler/icons-react";
import type { MiniPuzzle } from "../types";
import { useCreateMini, useDeleteMini, useRenamePuzzle, useSolvePuzzle } from "../api";
import { notifyError, showSheetWarning } from "../util";
import { ConfirmModal } from "./ConfirmModal";
import { SolveModal } from "./PuzzleEditCells";

interface Props {
  parentId: number;
  minis: MiniPuzzle[];
  uid: string;
  canManage?: boolean;
}

export function MiniPuzzlePanel({ parentId, minis, uid, canManage = false }: Props) {
  const stacked = useStackedRows();
  const [newName, setNewName] = useState("");
  const [solveInputs, setSolveInputs] = useState<Record<number, string>>({});
  const createMini = useCreateMini(uid);
  const deleteMini = useDeleteMini(uid);
  const solvePuzzle = useSolvePuzzle(uid);
  const [solveMini, setSolveMini] = useState<number | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<MiniPuzzle | null>(null);
  const renamePuzzle = useRenamePuzzle(uid);
  // The mini being renamed and the text in its box.
  const [renaming, setRenaming] = useState<{ id: number; text: string } | null>(null);
  // Names saved but not yet back from the server: shown at once, dropped when the
  // board carries them (or the save fails, which puts the old name back).
  const [pendingNames, setPendingNames] = useState<Record<number, string>>({});

  useEffect(() => {
    setPendingNames((prev) => {
      const left = Object.fromEntries(Object.entries(prev).filter(
        ([id, name]) => minis.some((m) => m.id === Number(id) && m.name !== name)));
      return Object.keys(left).length === Object.keys(prev).length ? prev : left;
    });
  }, [minis]);


  // Enter or the tick saves; Escape or the cross abandons. A blank or unchanged
  // name just closes the box. A mini's thread never clashes with a channel, so
  // there is no channel-suffix prompt here (unlike the drawer's rename).
  function commitRename(mini: MiniPuzzle) {
    if (!renaming) return;
    const name = renaming.text.trim();
    setRenaming(null);
    if (!name || name === (pendingNames[mini.id] ?? mini.name)) return;
    setPendingNames((prev) => ({ ...prev, [mini.id]: name }));
    // mutateAsync, not mutate's per-call callbacks: those fire only for the latest
    // call, so renaming a second mini before the first returned lost the first's
    // failure (review 2026-12-08). Each promise settles for its own rename.
    renamePuzzle.mutateAsync({ puzzleId: mini.id, name }).then(showSheetWarning, (err) => {
      setPendingNames((prev) => withoutFailedName(prev, mini.id, name));
      notifyError(err);
    });
  }

  function setSolveInput(id: number, val: string) {
    setSolveInputs((prev) => ({ ...prev, [id]: val }));
  }

  function runDeleteMini() {
    if (!deleteTarget) return;
    deleteMini.mutate(
      { parentId, miniId: deleteTarget.id },
      {
        onSuccess: (data) => {
          showSheetWarning(data);
          setDeleteTarget(null);
        },
        onError: notifyError,
      }
    );
  }

  return (
    <Box p="xs" bg="var(--mantine-color-gray-0)" style={{ borderTop: "1px solid var(--mantine-color-gray-3)" }}>
      <Stack gap="xs">
        {minis.length === 0 && (
          <Text size="sm" c="dimmed">No mini-puzzles yet.</Text>
        )}
        {minis.map((mini, i) => {
          const solve = () =>
            solvePuzzle.mutate(
              { puzzleId: mini.id, solution: solveInputs[mini.id] },
              { onSuccess: () => setSolveInput(mini.id, ""), onError: notifyError }
            );
          const editing = renaming?.id === mini.id;
          const label = (
            <>
              <Text size="sm" fw={500} style={{ minWidth: 24 }}>{i + 1}.</Text>
              {editing ? (
                <>
                  <TextInput
                    size="xs"
                    aria-label="Mini-puzzle name"
                    value={renaming.text}
                    onChange={(e) => setRenaming({ id: mini.id, text: e.currentTarget.value })}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commitRename(mini);
                      if (e.key === "Escape") setRenaming(null);
                    }}
                    autoFocus
                    style={{ flex: 1 }}
                  />
                  <ActionIcon size="sm" variant="light" color="green" aria-label="Save name"
                    onClick={() => commitRename(mini)}>
                    <IconCheck size={14} />
                  </ActionIcon>
                  <ActionIcon size="sm" variant="subtle" color="gray" aria-label="Cancel rename"
                    onClick={() => setRenaming(null)}>
                    <IconX size={14} />
                  </ActionIcon>
                </>
              ) : (
                <>
                  <Text size="sm" style={{ flex: 1 }}>{pendingNames[mini.id] ?? mini.name}</Text>
                  {/* Renaming is organiser-tier on the server, like delete. */}
                  {canManage && (
                    <Tooltip label="Rename mini-puzzle">
                      <ActionIcon size="sm" variant="subtle" color="gray"
                        aria-label="Rename mini-puzzle"
                        onClick={() => setRenaming({
                          id: mini.id, text: pendingNames[mini.id] ?? mini.name })}>
                        <IconPencil size={14} />
                      </ActionIcon>
                    </Tooltip>
                  )}
                </>
              )}
            </>
          );
          const answer = mini.solved ? (
            <Badge color="green" variant="light">{mini.solution}</Badge>
          ) : (
            <TextInput
              size="xs"
              placeholder="Answer…"
              value={solveInputs[mini.id] ?? ""}
              onChange={(e) => setSolveInput(mini.id, e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && solveInputs[mini.id]) solve();
              }}
              style={stacked ? { flex: 1 } : { width: 160 }}
            />
          );
          const buttons = (
            <>
              {mini.solved ? (
                // Opens the answer window: the answer's pencil changes it, and
                // Mark unsolved is there too.
                <Tooltip label="Change answer or unsolve">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color="gray"
                    aria-label="Change answer or unsolve"
                    onClick={() => setSolveMini(mini.id)}
                  >
                    <IconEdit size={14} />
                  </ActionIcon>
                </Tooltip>
              ) : (
                <Tooltip label="Mark solved">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color="green"
                    disabled={!solveInputs[mini.id]}
                    onClick={solve}
                  >
                    <IconCheck size={14} />
                  </ActionIcon>
                </Tooltip>
              )}
              {canManage && (
                <Tooltip label="Delete mini-puzzle">
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color="red"
                    onClick={() => setDeleteTarget(mini)}
                  >
                    <IconTrash size={14} />
                  </ActionIcon>
                </Tooltip>
              )}
            </>
          );
          // Phone width: the name keeps the whole line and the answer drops to the
          // next one (beside it, the name wrapped a few letters at a time).
          return stacked ? (
            <Box key={mini.id}>
              <Group gap="xs" wrap="nowrap">{label}</Group>
              <Group gap="xs" wrap="nowrap" mt={4} pl={32}>
                {answer}
                {mini.solved && <Box style={{ flex: 1 }} />}
                {buttons}
              </Group>
            </Box>
          ) : (
            <Group key={mini.id} gap="xs" wrap="nowrap">
              {label}
              {answer}
              {buttons}
            </Group>
          );
        })}

        <Group gap="xs">
          <TextInput
            size="xs"
            placeholder="New mini-puzzle name…"
            value={newName}
            onChange={(e) => setNewName(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && newName.trim()) {
                createMini.mutate(
                  { puzzleId: parentId, name: newName.trim() },
                  { onSuccess: () => setNewName(""), onError: notifyError }
                );
              }
            }}
            style={{ flex: 1 }}
          />
          <Button
            size="xs"
            disabled={!newName.trim()}
            loading={createMini.isPending}
            onClick={() => {
              createMini.mutate(
                { puzzleId: parentId, name: newName.trim() },
                { onSuccess: () => setNewName(""), onError: notifyError }
              );
            }}
          >
            Add Mini
          </Button>
        </Group>
      </Stack>
      <SolveModal
        puzzle={minis.find((m) => m.id === solveMini) ?? null}
        uid={uid}
        onClose={() => setSolveMini(null)}
        onReopen={(id) => {
          if (!minis.some((m) => m.id === id)) return false;
          setSolveMini(id);
          return true;
        }}
        mini
      />
      <ConfirmModal
        opened={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        onConfirm={runDeleteMini}
        title="Delete mini-puzzle"
        message={`Permanently delete "${deleteTarget?.name ?? ""}", its Discord thread and its sheet tab? This cannot be undone.`}
        confirmLabel="Delete mini"
        confirmColor="red"
      />
    </Box>
  );
}

/** The pending names once the save of *name* for mini *id* failed: that name is
 *  dropped (the board's name shows again), unless a newer rename has replaced it. */
export function withoutFailedName(pending: Record<number, string>, id: number, name: string) {
  if (pending[id] !== name) return pending;
  const { [id]: _gone, ...rest } = pending;
  return rest;
}
