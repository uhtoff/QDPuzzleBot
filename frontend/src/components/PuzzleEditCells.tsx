import { memo, useState, useEffect } from "react";
import {
  ActionIcon,
  Badge,
  Button,
  Code,
  Collapse,
  Divider,
  Group,
  LoadingOverlay,
  Menu,
  Modal,
  NumberInput,
  Popover,
  Stack,
  Switch,
  Text,
  TextInput,
  Tooltip,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { IconChevronDown, IconChevronUp, IconPencil, IconX } from "@tabler/icons-react";
import type { Puzzle } from "../types";
import { ApiError, useEditAnswer, useRemoveAnswer, useSetExpectedAnswers, useSolvePuzzle, useUnsolvePuzzle, type SolveMode } from "../api";
import { SOLVE_BUTTON_TOOLTIPS, answerProgress, canSubmitAnswer, cutShortPrompt, wouldReopenOnRemove } from "../lib/answers";
import { notifyError, showSheetWarning, priorityColor, statusColor, formatStatus, formatPriority } from "../util";

// Stored (lowercase) values -- these go to the API verbatim. The Title Case a
// user sees is produced by formatStatus/formatPriority at render. Sending the
// label is what used to store "Very High" from here and "very high" from the bot.
const UNSOLVED_STATUS_OPTIONS = ["unstarted", "in progress", "stuck", "needs extraction", "needs submission"];
const SOLVED_STATUS_OPTIONS = ["solved", "backsolved"];
const PRIORITY_OPTIONS = ["low", "medium", "high", "very high"];

export type SolveTarget = Pick<
  Puzzle,
  "id" | "name" | "solved" | "solution" | "answers" | "expected_answers" | "expected_answers_confirmed"
>;

/**
 * Click a status badge to pick a new one. "Solved"/"Backsolved" are owned by
 * the solve/unsolve machinery, not this field: while solved, only toggling
 * between them is offered; while unsolved, neither is offered (use the solve
 * action instead) since the backend now rejects both transitions.
 *
 * Mounts Mantine's Menu lazily on click so hundreds of idle table rows don't
 * each instantiate a Floating-UI engine and menu item tree.
 */
export const StatusCell = memo(function StatusCell({
  value,
  solved,
  onChange,
  defaultOpened = false,
}: {
  value: string | null;
  solved: boolean;
  onChange: (v: string) => void;
  defaultOpened?: boolean;
}) {
  const [opened, setOpened] = useState(defaultOpened);
  const badge = (
    <Badge
      variant="light"
      color={statusColor(value)}
      style={{ cursor: "pointer" }}
      onClick={!opened ? () => setOpened(true) : undefined}
    >
      {formatStatus(value) || "set status"}
    </Badge>
  );
  if (!opened) return badge;
  const options = solved ? SOLVED_STATUS_OPTIONS : UNSOLVED_STATUS_OPTIONS;
  return (
    <Menu opened={opened} onChange={setOpened} position="bottom-start" withinPortal shadow="md">
      <Menu.Target>{badge}</Menu.Target>
      <Menu.Dropdown>
        {options.map((s) => (
          <Menu.Item
            key={s}
            onClick={() => {
              setOpened(false);
              onChange(s);
            }}
          >
            {formatStatus(s)}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
});

export const PriorityCell = memo(function PriorityCell({
  value,
  onChange,
  defaultOpened = false,
}: {
  value: string | null;
  onChange: (v: string) => void;
  defaultOpened?: boolean;
}) {
  const [opened, setOpened] = useState(defaultOpened);
  const badge = (
    <Badge
      variant="dot"
      color={priorityColor(value)}
      style={{ cursor: "pointer" }}
      onClick={!opened ? () => setOpened(true) : undefined}
    >
      {formatPriority(value) || "set"}
    </Badge>
  );
  if (!opened) return badge;
  return (
    <Menu opened={opened} onChange={setOpened} position="bottom-start" withinPortal shadow="md">
      <Menu.Target>{badge}</Menu.Target>
      <Menu.Dropdown>
        {PRIORITY_OPTIONS.map((p) => (
          <Menu.Item
            key={p}
            onClick={() => {
              setOpened(false);
              onChange(p);
            }}
          >
            {formatPriority(p)}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
});

/** Click the type text to edit it inline. */
export const TypeCell = memo(function TypeCell({
  value,
  onSave,
  defaultOpened = false,
}: {
  value: string | null;
  onSave: (v: string) => void;
  defaultOpened?: boolean;
}) {
  const [opened, setOpened] = useState(defaultOpened);
  const [text, setText] = useState(value || "");

  function save() {
    onSave(text.trim());
    setOpened(false);
  }

  const label = (
    <Text
      size="sm"
      c={value ? undefined : "dimmed"}
      style={{ cursor: "pointer" }}
      onClick={() => {
        setText(value || "");
        setOpened((o) => !o);
      }}
    >
      {value || "set type"}
    </Text>
  );

  if (!opened) return label;

  return (
    <Popover opened={opened} onClose={() => setOpened(false)} position="bottom-start" withArrow shadow="md">
      <Popover.Target>{label}</Popover.Target>
      <Popover.Dropdown>
        <Group gap="xs">
          <TextInput
            size="xs"
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            onKeyDown={(e) => e.key === "Enter" && save()}
            data-autofocus
          />
          <Button size="xs" onClick={save}>
            Save
          </Button>
        </Group>
      </Popover.Dropdown>
    </Popover>
  );
});

/**
 * Modal to solve, unsolve, or amend a puzzle's answers.
 *
 * Shows each recorded answer as a chip (edit inline, or take it back), one
 * Answer box with **Solve** / **Partial** / **Add answer** (each with a
 * tooltip). Solving short of a declared count returns a 409; the modal then
 * offers the three-way choice (solve short / just add / cancel). Solved
 * puzzles keep **Mark unsolved**. Under Advanced: the "Expected answers"
 * editor (not for a mini) and, while unsolved, **Mark complete**.
 */
export function SolveModal({
  puzzle,
  uid,
  onClose,
  mini = false,
}: {
  puzzle: SolveTarget | null;
  uid: string;
  onClose: () => void;
  /** A mini puzzle has one answer: no Expected answers editor (the server refuses a count). */
  mini?: boolean;
}) {
  const solve = useSolvePuzzle(uid);
  const unsolve = useUnsolvePuzzle(uid);
  const setExpected = useSetExpectedAnswers(uid);
  const editAnswer = useEditAnswer(uid);
  const removeAnswer = useRemoveAnswer(uid);
  const busy =
    solve.isPending || unsolve.isPending || setExpected.isPending || editAnswer.isPending || removeAnswer.isPending;
  const [answerText, setAnswerText] = useState("");
  // Chip being edited (answer id) and its draft text.
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  // Expected-count editor drafts.
  const [expectedDraft, setExpectedDraft] = useState<number | string>(1);
  const [guessDraft, setGuessDraft] = useState(true);
  // Set when the server refused a solve that would fall short of the count.
  const [short, setShort] = useState<{ have: number; expected: number; mode: SolveMode; text: string } | null>(null);
  // Set when taking back a chip would reopen the solved puzzle: confirm first.
  const [reopen, setReopen] = useState<{ answerId: number; answer: string; have: number; expected: number } | null>(
    null,
  );
  // Secondary actions live behind an "Advanced" collapse (mirrors NewHuntModal).
  const [advancedOpen, setAdvancedOpen] = useState(false);

  function send(mode: SolveMode, text: string, allowShort = false) {
    if (!puzzle || busy) return;
    solve.mutate(
      { puzzleId: puzzle.id, solution: text, mode, allowShort: allowShort || undefined },
      {
        onSuccess: (data) => {
          const msg = data.solved
            ? `Marked \"${puzzle.name}\" solved`
            : mode === "add"
              ? `Added answer to \"${puzzle.name}\"`
              : `Marked \"${puzzle.name}\" partially solved`;
          notifications.show({ message: msg, color: data.solved ? "green" : "blue" });
          showSheetWarning(data);
          setAnswerText("");
          setShort(null);
          onClose();
        },
        onError: (e) => {
          if (e instanceof ApiError && e.slug === "answers_short") {
            setShort({ have: Number(e.detail.have), expected: Number(e.detail.expected), mode, text });
            return;
          }
          notifyError(e);
        },
      },
    );
  }

  function submit(mode: SolveMode) {
    if (!puzzle || busy) return;
    const value = answerText.trim();
    if (!canSubmitAnswer(mode, value, puzzle.solved)) return;
    send(mode, value);
  }

  // Solve a puzzle that has no text answer (interactions, etc.): record a tick as
  // the solution. Mirrors the bot's !mark_as_complete (full solve with "✅").
  function markComplete() {
    if (!puzzle || puzzle.solved || busy) return;
    solve.mutate(
      { puzzleId: puzzle.id, solution: "✅", mode: "full" },
      {
        onSuccess: (data) => {
          notifications.show({ message: `Marked \"${puzzle.name}\" solved`, color: "green" });
          showSheetWarning(data);
          onClose();
        },
        onError: notifyError,
      },
    );
  }

  // Clear the solution and move the channel back to unsolved. Opening this modal
  // is the deliberate step (no confirm dialog). Close immediately and rely on the
  // error toast; a failed unsolve self-corrects on the next query invalidation.
  function unsolvePuzzle() {
    if (!puzzle || busy) return;
    unsolve.mutate({ puzzleId: puzzle.id }, { onError: notifyError });
    onClose();
  }

  function saveExpected() {
    if (!puzzle || busy) return;
    const count = Number(expectedDraft);
    if (!Number.isInteger(count) || count < 1 || count > 50) return;
    setExpected.mutate(
      { puzzleId: puzzle.id, count, guess: guessDraft },
      {
        onSuccess: () => notifications.show({ message: "Expected answers saved", color: "green" }),
        onError: notifyError,
      },
    );
  }

  function saveEdit(answerId: number) {
    if (!puzzle || busy) return;
    const text = editText.trim();
    if (!text) return;
    editAnswer.mutate(
      { puzzleId: puzzle.id, answerId, answer: text },
      { onSuccess: () => setEditingId(null), onError: notifyError },
    );
  }

  function removeChip(answerId: number, confirmReopen = false) {
    if (!puzzle || busy) return;
    const chip = puzzle.answers.find((a) => a.id === answerId);
    if (!confirmReopen && chip && wouldReopenOnRemove(puzzle)) {
      setReopen({
        answerId,
        answer: chip.answer,
        have: puzzle.answers.length - 1,
        expected: puzzle.expected_answers,
      });
      return;
    }
    removeAnswer.mutate(
      { puzzleId: puzzle.id, answerId, confirmReopen: confirmReopen || undefined },
      {
        onSuccess: () => setReopen(null),
        onError: (e) => {
          // Stale state: the server says this take-back reopens after all.
          if (e instanceof ApiError && e.slug === "would_reopen") {
            setReopen({
              answerId,
              answer: String(e.detail.answer ?? chip?.answer ?? ""),
              have: Number(e.detail.have),
              expected: Number(e.detail.expected),
            });
            return;
          }
          setReopen(null);
          notifyError(e);
        },
      },
    );
  }

  // Every field below is a draft for ONE puzzle, and this modal is a
  // long-lived instance whose `puzzle` prop swaps underneath it — so all of
  // them have to be reset together when the puzzle changes, not just the one
  // being prefilled. Clearing only some left an answer typed for puzzle A
  // sitting in the Answer box when the modal reopened on puzzle B, where a
  // single click on Solve submitted A's answer against B.
  //
  // The reset also runs when `puzzle` goes null (the modal closing), which is
  // what makes an abandoned draft not survive to the next puzzle at all.
  useEffect(() => {
    setAnswerText("");
    setEditingId(null);
    setEditText("");
    setShort(null);
    setReopen(null);
    setExpectedDraft(Math.max(1, puzzle?.expected_answers ?? 1));
    setGuessDraft(!(puzzle?.expected_answers_confirmed ?? false));
    setAdvancedOpen(false);
  }, [puzzle?.id]);

  const isSolved = puzzle?.solved ?? false;
  const progress = puzzle ? answerProgress(puzzle) : null;

  const advancedToggle = (
    <>
      <Divider />
      <Group onClick={() => setAdvancedOpen((o) => !o)} style={{ cursor: "pointer" }}>
        {advancedOpen ? <IconChevronUp size={16} /> : <IconChevronDown size={16} />}
        <Text size="sm" fw={600}>
          Advanced
        </Text>
      </Group>
    </>
  );

  return (
    <Modal
      opened={puzzle !== null}
      onClose={onClose}
      title={puzzle ? (isSolved ? puzzle.name : `Solve — ${puzzle.name}`) : "Solve"}
      centered
      closeOnClickOutside={!busy}
      closeOnEscape={!busy}
    >
      {puzzle && (
        <Stack pos="relative">
          <LoadingOverlay visible={busy} />

          <Stack gap={4}>
            <Text size="sm" fw={600}>
              {progress ? `Answers (${progress})` : "Answers"}
            </Text>
            {puzzle.answers.length === 0 ? (
              <Text size="sm" c="dimmed">
                None yet.
              </Text>
            ) : (
              <Group gap="xs">
                {puzzle.answers.map((a) =>
                  editingId === a.id ? (
                    <Group key={a.id} gap={4} wrap="nowrap">
                      <TextInput
                        size="xs"
                        value={editText}
                        onChange={(e) => setEditText(e.currentTarget.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveEdit(a.id);
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        disabled={busy}
                        autoFocus
                      />
                      <Button size="compact-xs" onClick={() => saveEdit(a.id)} disabled={!editText.trim()}>
                        Save
                      </Button>
                      <Button size="compact-xs" variant="subtle" onClick={() => setEditingId(null)}>
                        Cancel
                      </Button>
                    </Group>
                  ) : (
                    <Badge
                      key={a.id}
                      size="lg"
                      variant="light"
                      color="green"
                      tt="none"
                      rightSection={
                        <Tooltip label={wouldReopenOnRemove(puzzle) ? "Take back this answer (reopens the puzzle)" : "Take back this answer"}>
                          <ActionIcon
                            size="xs"
                            variant="transparent"
                            color="red"
                            aria-label="Take back this answer"
                            onClick={() => removeChip(a.id)}
                            disabled={busy}
                          >
                            <IconX size={12} />
                          </ActionIcon>
                        </Tooltip>
                      }
                      leftSection={
                        <Tooltip label="Edit this answer">
                          <ActionIcon
                            size="xs"
                            variant="transparent"
                            aria-label="Edit this answer"
                            onClick={() => {
                              setEditingId(a.id);
                              setEditText(a.answer);
                            }}
                            disabled={busy}
                          >
                            <IconPencil size={12} />
                          </ActionIcon>
                        </Tooltip>
                      }
                    >
                      {a.answer}
                    </Badge>
                  ),
                )}
              </Group>
            )}
            {reopen && (
              <Stack gap="xs">
                <Text size="sm">
                  Taking back <Code>{reopen.answer}</Code> leaves {reopen.have} of {reopen.expected} answers, so this
                  puzzle reopens: its channel and sheet go back to unsolved.
                </Text>
                <Group gap="xs">
                  <Button
                    color="red"
                    onClick={() => removeChip(reopen.answerId, true)}
                    loading={removeAnswer.isPending}
                  >
                    Take back and reopen
                  </Button>
                  <Button variant="subtle" color="gray" onClick={() => setReopen(null)}>
                    Cancel
                  </Button>
                </Group>
              </Stack>
            )}
          </Stack>

          <TextInput
            label="Answer"
            description={
              isSolved
                ? "Adds another answer to this puzzle."
                : "Solve posts the SOLVED message to the channel and archives the sheet."
            }
            value={answerText}
            onChange={(e) => setAnswerText(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") submit(isSolved ? "add" : "full");
            }}
            disabled={busy || short !== null}
          />

          {short ? (
            <Stack gap="xs">
              <Text size="sm">
                {cutShortPrompt(short.have, short.expected)}
              </Text>
              <Button color="green" onClick={() => send(short.mode, short.text, true)} loading={solve.isPending}>
                Solve with {short.have} answers
              </Button>
              <Button variant="light" onClick={() => send("add", short.text)} loading={solve.isPending}>
                Just add the answer
              </Button>
              <Button variant="subtle" color="gray" onClick={() => setShort(null)}>
                Cancel
              </Button>
            </Stack>
          ) : (
            // data-disabled, not disabled: a disabled button fires no mouse
            // events, so its tooltip would never show (or never close).
            // submit() refuses an empty answer itself.
            <Group gap="xs">
              {!isSolved && (
                <Tooltip label={SOLVE_BUTTON_TOOLTIPS.full}>
                  <Button
                    color="green"
                    onClick={() => submit("full")}
                    loading={solve.isPending}
                    data-disabled={!answerText.trim() || undefined}
                  >
                    Solve
                  </Button>
                </Tooltip>
              )}
              {!isSolved && (
                <Tooltip label={SOLVE_BUTTON_TOOLTIPS.partial}>
                  <Button
                    color="blue"
                    variant="light"
                    onClick={() => submit("partial")}
                    loading={solve.isPending}
                    data-disabled={!answerText.trim() || undefined}
                  >
                    Partial
                  </Button>
                </Tooltip>
              )}
              <Tooltip label={SOLVE_BUTTON_TOOLTIPS.add}>
                <Button
                  color="teal"
                  variant="light"
                  onClick={() => submit("add")}
                  loading={solve.isPending}
                  data-disabled={!answerText.trim() || undefined}
                >
                  Add answer
                </Button>
              </Tooltip>
            </Group>
          )}

          {isSolved && (
            <>
              <Button color="red" onClick={unsolvePuzzle} loading={unsolve.isPending}>
                Mark unsolved
              </Button>
              <Text size="sm" c="dimmed">
                Clears the solution and moves the channel back to unsolved. You can re-solve it later.
              </Text>
            </>
          )}

          {(!mini || !isSolved) && (
            <>
              {advancedToggle}
              <Collapse in={advancedOpen}>
                <Stack gap="sm" pb="sm">
                  {!mini && (
                    <Group align="flex-end" gap="xs">
                      <NumberInput
                        label="Expected answers"
                        min={1}
                        max={50}
                        allowDecimal={false}
                        value={expectedDraft}
                        onChange={setExpectedDraft}
                        disabled={busy}
                        w={140}
                      />
                      <Switch
                        label="guess"
                        checked={guessDraft}
                        onChange={(e) => setGuessDraft(e.currentTarget.checked)}
                        disabled={busy}
                        mb={8}
                      />
                      <Button variant="light" onClick={saveExpected} loading={setExpected.isPending}>
                        Save
                      </Button>
                    </Group>
                  )}
                  {!isSolved && (
                    <Button color="green" variant="outline" onClick={markComplete} loading={solve.isPending}>
                      Mark complete (no answer)
                    </Button>
                  )}
                </Stack>
              </Collapse>
            </>
          )}
        </Stack>
      )}
    </Modal>
  );
}
