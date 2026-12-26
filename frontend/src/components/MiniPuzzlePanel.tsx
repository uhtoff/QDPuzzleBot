import { useState } from "react";
import { ActionIcon, Anchor, Badge, Box, Button, Group, Indicator, Stack, Text, Tooltip } from "@mantine/core";
import { IconCircleCheck, IconCircleX, IconNote } from "@tabler/icons-react";
import type { MiniPuzzle } from "../types";
import { useCreateMini } from "../api";
import { NameListField } from "./NameListField";
import { createEach, listSummary, planList } from "../lib/nameList";
import { trackInToast } from "../lib/progressToast";
import { notifyError } from "../util";
import { SolveModal } from "./PuzzleEditCells";

interface Props {
  parentId: number;
  minis: MiniPuzzle[];
  uid: string;
  /** Opens the ordinary puzzle drawer on a child. */
  onOpen?: (mini: MiniPuzzle) => void;
}

/** The name box and Add Mini button: used under a puzzle's row and in its drawer. */
export function AddMiniForm({ parentId, uid, existing = [], autoFocus = false, onDone }: {
  parentId: number;
  uid: string;
  /** The names this puzzle's minis already have: a list marks and skips them. */
  existing?: string[];
  autoFocus?: boolean;
  /** Called after a mini is created. */
  onDone?: () => void;
}) {
  const [newName, setNewName] = useState("");
  // "Add several at once": one name per line. A name another mini of this
  // puzzle already has is noted and skipped (the server refuses it too).
  const [several, setSeveral] = useState(false);
  const plan = planList(newName, existing);
  const createMini = useCreateMini(uid);
  const submit = () => {
    if (several) {
      const wanted = plan.wanted;
      if (!wanted.length || plan.tooMany) return;
      setNewName("");
      setSeveral(false);
      void trackInToast({
        pending: `Making ${wanted.length} minis…`,
        run: () => createEach(wanted, (name) => createMini.mutateAsync({ puzzleId: parentId, name })),
        done: (result) => listSummary("mini", result),
        failed: (reason) => reason,
      }).then(() => onDone?.());
      return;
    }
    if (!newName.trim()) return;
    createMini.mutate(
      { puzzleId: parentId, name: newName.trim() },
      { onSuccess: () => { setNewName(""); onDone?.(); }, onError: notifyError }
    );
  };
  return (
    <Group gap="xs" align="flex-start">
      <NameListField
        size="xs"
        placeholder={several ? "New mini names…" : "New mini name…"}
        value={newName}
        onChange={setNewName}
        several={several}
        onSeveralChange={setSeveral}
        onSubmit={submit}
        autoFocus={autoFocus}
        notes={plan.notes}
      />
      <Button size="xs" loading={createMini.isPending} onClick={submit}
        disabled={several ? !plan.wanted.length || plan.tooMany : !newName.trim()}>
        {several ? `Add ${plan.wanted.length} ${plan.wanted.length === 1 ? "mini" : "minis"}` : "Add mini"}
      </Button>
    </Group>
  );
}

export function MiniPuzzlePanel({ parentId, minis, uid, onOpen }: Props) {
  const [solveMini, setSolveMini] = useState<number | null>(null);

  return (
    // Both colours follow the scheme: a fixed gray-0 here was a near-white band
    // under pale text in dark mode (user, 2026-12-26).
    <Box p="xs" bg="light-dark(var(--mantine-color-gray-0), var(--mantine-color-dark-6))"
         style={{ borderTop: "1px solid light-dark(var(--mantine-color-gray-3), var(--mantine-color-dark-4))" }}>
      <Stack gap="xs">
        {minis.length === 0 && (
          <Text size="sm" c="dimmed">No mini-puzzles yet.</Text>
        )}
        {minis.map((mini, i) => (
          <Group key={mini.id} gap="xs" wrap="nowrap">
            <Text size="sm" fw={500} style={{ minWidth: 24 }}>{i + 1}.</Text>
            <Box style={{ flex: 1, minWidth: 0 }}>
              {onOpen ? (
                <Anchor component="button" type="button" size="sm" c="inherit" ta="left"
                  onClick={() => onOpen(mini)}>
                  {mini.name}
                </Anchor>
              ) : (
                <Text size="sm">{mini.name}</Text>
              )}
            </Box>
            {mini.solved && <Badge color="green" variant="light">{mini.solution}</Badge>}
            {/* The ordinary row's two buttons: the solve dialog (which also
                changes an answer and unsolves) and the drawer. */}
            <Group gap={4} wrap="nowrap">
              {/* As on an ordinary row: green tick while unsolved, red cross once
                  solved, and either opens the solve dialog. */}
              <Tooltip label={mini.solved ? "Change answer or unsolve" : "Mark solved"}>
                <ActionIcon variant="subtle" color={mini.solved ? "red" : "green"}
                  aria-label={mini.solved ? "Unsolve" : "Solve"}
                  onClick={() => setSolveMini(mini.id)}>
                  {mini.solved ? <IconCircleX size={17} /> : <IconCircleCheck size={17} />}
                </ActionIcon>
              </Tooltip>
              {onOpen && (
                <Indicator label={mini.notes.length} size={16}
                  disabled={mini.notes.length === 0} color="blue" zIndex={1}>
                  <Tooltip label="Notes">
                    <ActionIcon variant="subtle" color="gray" aria-label="Notes"
                      onClick={() => onOpen(mini)}>
                      <IconNote size={16} />
                    </ActionIcon>
                  </Tooltip>
                </Indicator>
              )}
            </Group>
          </Group>
        ))}

        <AddMiniForm parentId={parentId} uid={uid} existing={minis.map((m) => m.name)} />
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
      />
    </Box>
  );
}
