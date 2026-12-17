import { useState } from "react";
import { Box, Button, Divider, Group, Menu, ScrollArea, Stack, Text, TextInput, Textarea, UnstyledButton } from "@mantine/core";
import { IconPlus } from "@tabler/icons-react";
import { ApiError, useAddGiven, useEditGiven, useRemoveGiven, type GivenDuplicates } from "../api";
import { editRepeats, planAdd, withoutDuplicates } from "../lib/given";
import type { GivenAnswer, Puzzle } from "../types";
import { notifyError } from "../util";

/** A paste waiting on the three-way question. */
interface Asking { text: string; items: string[]; duplicates: string[] }
/** One given answer being edited; `confirm` once its new text matches another. */
interface Editing { id: number; text: string; confirm: boolean }

/**
 * A puzzle's given answers: a pasted list the puzzle hands out (not its own
 * answers). Added, edited and removed here; placing them on minis comes later.
 * Everything shows at once and is put back, with a toast, if the server refuses.
 * Absent for a mini, whose payload has no `given_answers`.
 */
export function GivenAnswersSection({ puzzle, huntUid, editable = true }: {
  puzzle: Puzzle;
  huntUid: string;
  editable?: boolean;
}) {
  const [pasting, setPasting] = useState(false);
  const [text, setText] = useState("");
  const [asking, setAsking] = useState<Asking | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const add = useAddGiven(huntUid);
  const edit = useEditGiven(huntUid);
  const remove = useRemoveGiven(huntUid);

  const list = puzzle.given_answers;
  if (!list) return null; // a mini
  const sorted = [...list].sort((a, b) => a.position - b.position || a.id - b.id);
  const existing = sorted.map((x) => x.answer);

  function openPaste() {
    setPasting(true);
    setProblem(null);
  }
  function closePaste() {
    setPasting(false);
    setAsking(null);
    setProblem(null);
    setText("");
  }

  function send(pasted: string, items: string[], mode: GivenDuplicates) {
    const shown = mode === "skip" ? withoutDuplicates(existing, items) : items;
    closePaste();
    add.mutate({ puzzleId: puzzle.id, text: pasted, duplicates: mode, shown }, {
      onError: (err) => {
        // The list changed meanwhile: ask again with the server's list of repeats.
        if (err instanceof ApiError && err.slug === "given_duplicates") {
          const repeats = (err.detail.duplicates as string[] | undefined) ?? [];
          setPasting(true);
          setText(pasted);
          setAsking({ text: pasted, items, duplicates: repeats });
          return;
        }
        // Keep what was pasted, so a refusal does not cost the paste.
        setPasting(true);
        setText(pasted);
        notifyError(err);
      },
    });
  }

  function submitPaste() {
    let plan;
    try {
      plan = planAdd(existing, text);
    } catch (e) {
      setProblem(e instanceof RangeError ? e.message : String(e));
      return;
    }
    if (plan.kind === "empty") {
      setProblem("Paste at least one given answer.");
      return;
    }
    if (plan.kind === "ask") {
      setAsking({ text, items: plan.items, duplicates: plan.duplicates });
      return;
    }
    send(text, plan.items, "ask");
  }

  function sendEdit(e: Editing, confirmDuplicate: boolean) {
    setEditing(null);
    edit.mutate({ puzzleId: puzzle.id, answerId: e.id, answer: e.text, confirmDuplicate }, {
      onError: (err) => {
        if (err instanceof ApiError && err.slug === "given_duplicate") {
          setEditing({ ...e, confirm: true });
          return;
        }
        setEditing(e);
        notifyError(err);
      },
    });
  }

  function submitEdit() {
    if (!editing || !editing.text.trim()) return;
    if (!editing.confirm && editRepeats(sorted, editing.id, editing.text)) {
      setEditing({ ...editing, confirm: true });
      return;
    }
    sendEdit(editing, editing.confirm);
  }

  const hasList = sorted.length > 0;
  if (!editable && !hasList) return null;

  return (
    <Stack gap="xs">
      {hasList && <Divider label={`Given answers (${sorted.length})`} labelPosition="left" />}

      {hasList && (
        <ScrollArea.Autosize mah={150} type="auto" offsetScrollbars>
          <Group gap={4}>
            {sorted.map((a) => (
              <GivenChip key={a.id} given={a} editable={editable}
                onEdit={() => setEditing({ id: a.id, text: a.answer, confirm: false })}
                onRemove={() => remove.mutate({ puzzleId: puzzle.id, answerId: a.id }, { onError: notifyError })} />
            ))}
          </Group>
        </ScrollArea.Autosize>
      )}

      {editable && editing && (
        <Stack gap={4}>
          <Group gap="xs" wrap="nowrap" align="flex-end">
            <TextInput size="xs" style={{ flex: 1 }} aria-label="Given answer" value={editing.text}
              onChange={(ev) => setEditing({ ...editing, text: ev.currentTarget.value, confirm: false })}
              onKeyDown={(ev) => {
                if (ev.key === "Enter") submitEdit();
                if (ev.key === "Escape") setEditing(null);
              }}
              data-autofocus autoFocus />
            {!editing.confirm && (
              <>
                <Button size="xs" onClick={submitEdit}>Change</Button>
                <Button size="xs" variant="default" onClick={() => setEditing(null)}>Cancel</Button>
              </>
            )}
          </Group>
          {editing.confirm && (
            <>
              <Text size="xs">Another given answer is already {editing.text.trim().toUpperCase()}. Change it anyway?</Text>
              <Group gap="xs">
                <Button size="xs" onClick={() => sendEdit(editing, true)}>Change</Button>
                <Button size="xs" variant="default" onClick={() => setEditing(null)}>Cancel</Button>
              </Group>
            </>
          )}
        </Stack>
      )}

      {editable && !pasting && (
        <Group>
          <Button variant="subtle" size="xs" leftSection={<IconPlus size={14} />} onClick={openPaste}>
            {hasList ? "Add more" : "Add given answers"}
          </Button>
        </Group>
      )}

      {editable && pasting && (
        <Stack gap="xs">
          <Textarea
            placeholder="One per line, or separated by commas"
            aria-label="Given answers to add"
            value={text}
            onChange={(ev) => { setText(ev.currentTarget.value); setAsking(null); setProblem(null); }}
            autosize minRows={3} maxRows={10}
            error={problem}
            data-autofocus autoFocus
          />
          {asking ? (
            <Stack gap={4}>
              <Text size="xs">
                Already given, or repeated in this paste: {asking.duplicates.join(", ")}.
              </Text>
              <Group gap="xs">
                <Button size="xs" onClick={() => send(asking.text, asking.items, "all")}>Add all</Button>
                <Button size="xs" variant="light"
                  disabled={withoutDuplicates(existing, asking.items).length === 0}
                  onClick={() => send(asking.text, asking.items, "skip")}>
                  Add without duplicates
                </Button>
                <Button size="xs" variant="default" onClick={closePaste}>Cancel</Button>
              </Group>
            </Stack>
          ) : (
            <Group gap="xs">
              <Button size="xs" onClick={submitPaste} disabled={!text.trim()}>Add</Button>
              <Button size="xs" variant="default" onClick={closePaste}>Cancel</Button>
            </Group>
          )}
        </Stack>
      )}
    </Stack>
  );
}

/** One given answer as a chip, styled like AnswerChip. A click or tap opens its menu. */
function GivenChip({ given, editable, onEdit, onRemove }: {
  given: GivenAnswer;
  editable: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const body = (
    <Box
      px={6}
      py={2}
      style={{
        border: "1px solid var(--mantine-color-green-light-color)",
        borderRadius: "var(--mantine-radius-sm)",
        minWidth: 0,
        maxWidth: "100%",
      }}
    >
      <Text size="xs" ff="monospace" c="green" lineClamp={1}>{given.answer}</Text>
    </Box>
  );
  if (!editable || given.id < 0) return body; // a not-yet-saved chip has no id to act on
  return (
    <Menu position="bottom-start" withinPortal shadow="md" width={140}>
      <Menu.Target>
        <UnstyledButton aria-label={`Given answer ${given.answer}`} style={{ maxWidth: "100%" }}>{body}</UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item onClick={onEdit}>Edit</Menu.Item>
        <Menu.Item color="red" onClick={onRemove}>Remove</Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}
