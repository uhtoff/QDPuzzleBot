import { useEffect, useState } from "react";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import {
  ActionIcon,
  Anchor,
  Badge,
  Box,
  Button,
  Divider,
  Drawer,
  Group,
  Modal,
  Popover,
  ScrollArea,
  Stack,
  Text,
  Textarea,
  TextInput,
} from "@mantine/core";
import {
  IconBrowserPlus,
  IconCheck,
  IconCircleCheck,
  IconEdit,
  IconPlayerPlay,
  IconPlus,
  IconSend,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { answerProgress } from "../lib/answers";
import { extensionSupports, openPuzzle, workOn } from "../lib/extension";
import type { HuntDetail, Puzzle } from "../types";
import { notifications } from "@mantine/notifications";
import {
  useAddNote,
  useAddSheet,
  useCreatePuzzleVoice,
  useDeleteMini,
  useDeleteMinis,
  useDeletePuzzle,
  useEraseNote,
  useTakeSheet,
  useRenamePuzzle,
  useSetPuzzleLink,
  useUpdatePuzzle,
} from "../api";
import { PriorityCell, SolveModal, StatusCell, TypeCell } from "./PuzzleEditCells";
import { ConfirmModal } from "./ConfirmModal";
import { DeleteSheetModal, SheetActions } from "./SheetActions";
import { DiscordMarkdown } from "./DiscordMarkdown";
import { useChannelClashPrompt } from "./ChannelClashPrompt";
import { GivenAnswersSection } from "./GivenAnswersSection";
import { SheetPlaceSection } from "./GroupFile";
import { GivenMatchingPanel } from "./GivenMatchingPanel";
import { PuzzleImages } from "./PuzzleImages";
import { PuzzleVoiceControl } from "./PuzzleVoiceControl";
import { puzzleVoiceCount, voiceCreateNotices, type LiveVoice } from "../lib/voice";
import { TypedConfirmModal } from "./TypedConfirmModal";
import { AddMiniForm } from "./MiniPuzzlePanel";
import { minisRow } from "../lib/minisRow";
import { formatPriority, formatStatus, notifyError, priorityBadgeProps, showSheetWarning, statusBadgeProps } from "../util";
import { trackInToast } from "../lib/progressToast";

interface Props {
  puzzle: Puzzle | null;
  detail: HuntDetail;
  voice: LiveVoice;
  onClose: () => void;
  /** Set when `puzzle` is a child: the drawer is headed "parent › child" and
   *  leaves out what a child does not have (voice, type, and the extension's
   *  two buttons, which act on the parent's sheet and chat). */
  parent?: Puzzle | null;
  onOpenPuzzle?: (id: number) => void;
  /** Deep link: media whose editor the image strip should open. */
  openMediaId?: number | null;
  onMediaOpened?: () => void;
}

function MetaRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Group justify="space-between" wrap="nowrap">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      {children}
    </Group>
  );
}

export function PuzzleDrawer({ puzzle, parent = null, onOpenPuzzle, detail, voice, onClose, openMediaId = null, onMediaOpened }: Props) {
  const uid = detail.hunt.uid;
  const editable = !detail.hunt.archived;
  // A full-screen modal opened from the images strip: Esc there must not also
  // close the drawer (Mantine's Esc listeners all sit on the window).
  const [childModalOpen, setChildModalOpen] = useState(false);
  // The given-answers matching panel, opened for one puzzle: a different puzzle (or none) closes it.
  const [matchingFor, setMatchingFor] = useState<number | null>(null);
  // The panel is holding a selection or a question: Esc clears that before it closes the panel.
  const [matchingBusy, setMatchingBusy] = useState(false);
  const isNarrow = useMediaQuery("(max-width: 768px)") ?? false;
  const matchingOpen = puzzle !== null && parent === null && matchingFor === puzzle.id;
  useEffect(() => { setMatchingFor(null); }, [puzzle?.id]);
  const [text, setText] = useState("");
  const [sheetName, setSheetName] = useState("");
  const [linkUrl, setLinkUrl] = useState("");
  const [solveOpen, setSolveOpen] = useState(false);
  const [linkOpened, { open: openLink, close: closeLink }] = useDisclosure(false);
  const [renameEditing, setRenameEditing] = useState(false);
  const [renameTemp, setRenameTemp] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [addMiniOpen, setAddMiniOpen] = useState(false);
  const [deleteMinisOpen, setDeleteMinisOpen] = useState(false);
  const [eraseIndex, setEraseIndex] = useState<number | null>(null);
  const [deleteSheet, setDeleteSheet] = useState<{ id: number; name: string } | null>(null);
  const canManage = detail.hunt.can_manage;
  const sheetUrl = puzzle?.sheet_url ?? null;
  const puzzleUrl = puzzle?.url ?? null;
  const puzzleName = puzzle?.name ?? "";
  const minis = puzzle ? minisRow({ isMini: parent !== null, minis: puzzle.mini_puzzles, canManage, editable }) : null;

  const add = useAddNote(uid);
  const deletePuzzleMut = useDeletePuzzle(uid);
  const deleteMiniMut = useDeleteMini(uid);
  const deleteMinisMut = useDeleteMinis(uid);
  const erase = useEraseNote(uid);
  const update = useUpdatePuzzle(uid);
  const setLink = useSetPuzzleLink(uid);
  const addSheet = useAddSheet(uid);
  const takeSheet = useTakeSheet(uid);
  const rename = useRenamePuzzle(uid);
  const channelClash = useChannelClashPrompt();
  const createVoice = useCreatePuzzleVoice(uid);

  // The Drawer is a single long-lived instance: opening a different puzzle
  // swaps the `puzzle` prop underneath it and does NOT remount, so every
  // draft below described the previously viewed puzzle until it was cleared by
  // hand. That is how a note typed for A got saved onto B, and how the rename
  // box could sit open pre-filled with A's name over B's drawer.
  //
  // Keyed on the puzzle id, so it fires on every switch and on close
  // (`puzzle` goes null), which is what stops an abandoned draft surviving.
  // Anything added to this component that describes one puzzle belongs here.
  useEffect(() => {
    setText("");
    setSheetName("");
    setLinkUrl("");
    closeLink();
    setRenameEditing(false);
    setRenameTemp("");
    setSolveOpen(false);
    setDeleteOpen(false);
    setAddMiniOpen(false);
    setDeleteMinisOpen(false);
    // A note index, so the most obviously wrong thing to carry over: index 3
    // of A's notes is a different note, or none at all, in B's.
    setEraseIndex(null);
  }, [puzzle?.id]);

  function submitNote() {
    const note = text.trim();
    if (!note || !puzzle) return;
    add.mutate({ puzzleId: puzzle.id, note }, { onSuccess: () => setText(""), onError: notifyError });
  }

  function runCreateVoice() {
    if (!puzzle) return;
    createVoice.mutate(puzzle.id, {
      onSuccess: (data) => voiceCreateNotices(data).forEach((n) => notifications.show(n)),
      onError: notifyError,
    });
  }

  function submitSheet() {
    if (!puzzle) return;
    addSheet.mutate(
      { puzzleId: puzzle.id, name: sheetName.trim() },
      { onSuccess: () => setSheetName(""), onError: notifyError }
    );
  }

  function runDeletePuzzle() {
    if (!puzzle) return;
    const { id, name } = puzzle;
    // Close the dialog and the drawer on confirm; a toast follows the delete.
    setDeleteOpen(false);
    onClose();
    void trackInToast({
      pending: `Deleting "${name}"…`,
      // A child goes by its own route, nested under its parent: that one
      // re-renders the parent's roll-up and pinned list (the generic delete
      // is not for a child).
      run: () => (parent
        ? deleteMiniMut.mutateAsync({ parentId: parent.id, miniId: id })
        : deletePuzzleMut.mutateAsync(id)),
      done: () => ({ message: `"${name}" permanently deleted.` }),
      failed: (reason) => `Couldn't delete "${name}": ${reason}`,
    }).then(showSheetWarning);
  }

  function runDeleteMinis() {
    if (!puzzle) return;
    const { id, name } = puzzle;
    // Close the dialog on confirm; the work reports in a toast.
    setDeleteMinisOpen(false);
    void trackInToast({
      pending: `Deleting the minis of "${name}"…`,
      run: () => deleteMinisMut.mutateAsync(id),
      done: (data) => ({ message: `Deleted ${data.deleted} ${data.deleted === 1 ? "mini" : "minis"} of "${name}".` }),
      failed: (reason) => `Couldn't delete the minis of "${name}": ${reason}`,
    }).then(showSheetWarning);
  }

  // Enter or the tick button saves; Escape or the cross abandons. An unchanged
  // or blank name just closes the box without a round trip.
  const commitRename = () => {
    if (rename.isPending) return; // a second Enter while the first save is in flight
    const newName = renameTemp.trim();
    if (!puzzle || puzzle.id === undefined || !newName || newName === puzzle.name) {
      setRenameEditing(false);
      return;
    }
    const puzzleId = puzzle.id;
    const send = (acceptChannelSuffix: boolean) =>
      rename.mutate({ puzzleId, name: newName, acceptChannelSuffix }, {
        onSuccess: (data) => { showSheetWarning(data); setRenameEditing(false); },
        onError: (err) => {
          setRenameEditing(false);
          if (!channelClash.handle(err, () => send(true))) notifyError(err);
        },
      });
    send(false);
  };

  // A child's heading: "parent › child". The parent's name opens its drawer.
  const crumb = parent ? (
    <>
      <Anchor component="button" type="button" size="sm" c="dimmed"
        onClick={() => onOpenPuzzle?.(parent.id)}>
        {parent.name}
      </Anchor>
      <Text size="sm" c="dimmed">›</Text>
    </>
  ) : null;

  return (
    <Drawer
      opened={puzzle !== null}
      onClose={onClose}
      closeOnEscape={!childModalOpen && !matchingOpen && deleteSheet === null}
      position="right"
      size="md"
      title={
        // Renaming is organiser-tier on the server (the rename route), so the
        // control is not offered to anyone it would refuse.
        puzzle && editable && canManage ? (
          <Group gap={4} justify="center" wrap="nowrap">
            {renameEditing ? (
              <>
              <TextInput
                size="sm"
                value={renameTemp}
                onChange={(e) => setRenameTemp(e.currentTarget.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitRename();
                  if (e.key === "Escape") setRenameEditing(false);
                }}
                autoFocus
              />
              <ActionIcon variant="light" color="green" size="md" aria-label="Save name"
                loading={rename.isPending} onClick={commitRename}
              >
                <IconCheck size={16} />
              </ActionIcon>
              <ActionIcon variant="subtle" color="gray" size="md" aria-label="Cancel rename"
                disabled={rename.isPending} onClick={() => setRenameEditing(false)}
              >
                <IconX size={16} />
              </ActionIcon>
              </>
            ) : (
              <>
                {crumb}
                <Text size="sm" fw={600} style={{ cursor: "pointer" }}
                  onClick={() => { setRenameEditing(true); setRenameTemp(puzzle.name); }}
                >
                  {puzzle.name}
                </Text>
                <ActionIcon variant="subtle" size="sm" color="gray"
                  onClick={() => { setRenameEditing(true); setRenameTemp(puzzle.name); }}
                >
                  <IconEdit size={14} />
                </ActionIcon>
              </>
            )}
          </Group>
        ) : (puzzle ? <Group gap={4} wrap="nowrap">{crumb}<Text size="sm" fw={600}>{puzzle.name}</Text></Group> : "Puzzle")
      }
    >
      {puzzle && (
        <Stack>
          {!parent && extensionSupports("work") && sheetUrl && (
            <Button
              variant="light"
              leftSection={<IconPlayerPlay size={16} />}
              onClick={() => workOn({ id: puzzle.id, sheet_url: sheetUrl, hunt_uid: uid })}
            >
              Work on this puzzle
            </Button>
          )}
          {!parent && extensionSupports("openPuzzle") && sheetUrl && puzzleUrl && (
            <Button
              variant="light"
              leftSection={<IconBrowserPlus size={16} />}
              onClick={() => openPuzzle(puzzleName, sheetUrl, puzzleUrl)}
            >
              Open puzzle as a tab group
            </Button>
          )}
          {!parent && (
          <PuzzleVoiceControl
            voiceUrl={puzzle.voice_url}
            count={puzzleVoiceCount(puzzle, voice)}
            solved={puzzle.solved}
            archived={!editable}
            pending={createVoice.isPending}
            onCreate={runCreateVoice}
          />
          )}
          {editable ? (
            <Stack gap="xs">
              <MetaRow label="Status">
                <StatusCell
                  value={puzzle.status}
                  solved={puzzle.solved}
                  onChange={(status) =>
                    update.mutate({ puzzleId: puzzle.id, patch: { status } }, { onError: notifyError })
                  }
                />
              </MetaRow>
              <MetaRow label="Priority">
                <PriorityCell
                  value={puzzle.priority}
                  onChange={(priority) =>
                    update.mutate({ puzzleId: puzzle.id, patch: { priority } }, { onError: notifyError })
                  }
                />
              </MetaRow>
              <MetaRow label="Type">
                {/* Keyed: TypeCell keeps its own edit draft, which this
                    component cannot reach from the reset effect above. */}
                <TypeCell
                  key={puzzle.id}
                  value={puzzle.puzzle_type}
                  onSave={(puzzle_type) =>
                    update.mutate({ puzzleId: puzzle.id, patch: { puzzle_type } }, { onError: notifyError })
                  }
                />
              </MetaRow>
              <MetaRow label="Link">
                <Popover opened={linkOpened} onClose={closeLink} position="bottom-start" withArrow shadow="md">
                  <Popover.Target>
                    <Text
                      size="sm"
                      c={!puzzle.url ? "dimmed" : undefined}
                      style={{ cursor: "pointer" }}
                      onClick={() => {
                        setLinkUrl(puzzle.url || "");
                        openLink();
                      }}
                    >
                      {puzzle.url || "set link"}
                    </Text>
                  </Popover.Target>
                  <Popover.Dropdown>
                    <Group gap="xs">
                      <TextInput
                        size="xs"
                        placeholder="https://…"
                        value={linkUrl}
                        onChange={(e) => setLinkUrl(e.currentTarget.value)}
                        onKeyDown={(e) => e.key === "Enter" && setLink.mutate(
                          { puzzleId: puzzle.id, url: linkUrl.trim() },
                          { onSuccess: () => closeLink(), onError: notifyError }
                        )}
                        data-autofocus
                      />
                      <Button
                        size="xs"
                        onClick={() => {
                          setLink.mutate(
                            { puzzleId: puzzle.id, url: linkUrl.trim() },
                            { onSuccess: () => closeLink(), onError: notifyError }
                          );
                        }}
                        loading={setLink.isPending}
                      >
                        Save
                      </Button>
                    </Group>
                  </Popover.Dropdown>
                </Popover>
              </MetaRow>
            </Stack>
          ) : (
            <Group gap="xs">
              {puzzle.status && <Badge {...statusBadgeProps(puzzle.status)}>{formatStatus(puzzle.status)}</Badge>}
              {puzzle.priority && <Badge {...priorityBadgeProps(puzzle.priority)}>{formatPriority(puzzle.priority)}</Badge>}
              {puzzle.puzzle_type && <Text size="sm">{puzzle.puzzle_type}</Text>}
            </Group>
          )}

          {puzzle.solved && puzzle.solution ? (
            <Badge color="green" variant="light" size="lg">
              Solved: {puzzle.solution}
              {answerProgress(puzzle) ? ` (${answerProgress(puzzle)})` : ""}
            </Badge>
          ) : (
            editable && (
              <Button
                color="green"
                variant="light"
                leftSection={<IconCircleCheck size={16} />}
                onClick={() => setSolveOpen(true)}
              >
                Mark solved
              </Button>
            )
          )}

          {minis && (
            <>
              <Divider label="Minis" labelPosition="left" />
              <Stack gap="xs">
                <Text size="sm">{minis.summary}</Text>
                {(minis.canAdd || minis.canDeleteAll) && (
                  <Group gap="xs">
                    {minis.canAdd && !addMiniOpen && (
                      <Button variant="light" size="xs" leftSection={<IconPlus size={14} />}
                        onClick={() => setAddMiniOpen(true)}>
                        Add mini
                      </Button>
                    )}
                    {minis.canDeleteAll && (
                      <Button color="red" variant="light" size="xs" leftSection={<IconTrash size={14} />}
                        onClick={() => setDeleteMinisOpen(true)}>
                        Delete all minis…
                      </Button>
                    )}
                  </Group>
                )}
                {minis.canAdd && addMiniOpen && (
                  <AddMiniForm parentId={puzzle.id} uid={uid}
                    existing={(puzzle.mini_puzzles ?? []).map((m) => m.name)} autoFocus onDone={() => setAddMiniOpen(false)} />
                )}
              </Stack>
            </>
          )}

          {/* Keyed: it holds a half-typed paste and an edit target, both of
              which belong to whichever puzzle was open when they began. A
              child has none, and the section hides itself without the key.
              Not the bare puzzle id: PuzzleImages below is a sibling keyed by
              it, and two siblings with one key are duplicated on re-render. */}
          {!parent && <GivenAnswersSection key={`given-${puzzle.id}`} puzzle={puzzle} huntUid={uid} editable={editable}
            onSortOntoMinis={() => setMatchingFor(puzzle.id)} />}
          <Modal
            opened={matchingOpen}
            onClose={() => setMatchingFor(null)}
            closeOnEscape={!matchingBusy}
            size="72rem"
            fullScreen={isNarrow}
            title={`Matching: ${puzzle.name}`}
            closeButtonProps={{ "aria-label": "Close" }}
            styles={{ body: { padding: 0 }, title: { fontWeight: 700 } }}
          >
            {/* Rendered from the drawer's live copy of the puzzle, so another solver's
                changes show; mounted only while open, so it starts afresh each time. */}
            {matchingOpen && (
              <GivenMatchingPanel puzzle={puzzle} detail={detail} layout={isNarrow ? "phone" : "desktop"}
                onBusyChange={setMatchingBusy} />
            )}
          </Modal>

          <Divider label="Images" labelPosition="left" />
          {/* Keyed for the same reason: it holds the markup target and the
              remove-confirmation target, both of which are images belonging to
              whichever puzzle was open when they were picked. */}
          <PuzzleImages key={puzzle.id} puzzleId={puzzle.id} puzzleName={puzzle.name} uid={uid} editable={editable} openMediaId={openMediaId} onOpened={onMediaOpened} onModalOpenChange={setChildModalOpen} />

          <Divider label="Sheets" labelPosition="left" />
          <Stack gap="xs">
            {!parent && (
              <SheetPlaceSection
                key={`place-${puzzle.id}`}
                puzzle={puzzle}
                uid={uid}
                editable={editable && canManage}
                hasFolder={detail.hunt.drive_folder_url != null}
              />
            )}
            {puzzle.sheets.length === 0 && (
              <Text c="dimmed" size="sm">
                No additional sheets.
              </Text>
            )}
            {puzzle.sheets.map((s) => {
              const url = s.url;
              return (
                <Group key={s.id} justify="space-between" wrap="nowrap">
                  {url ? (
                    <Anchor href={url} target="_blank" size="sm" lineClamp={1}>
                      {s.name}
                    </Anchor>
                  ) : (
                    <Text size="sm" lineClamp={1}>
                      {s.name}
                    </Text>
                  )}
                  {/* A tab listed from the puzzle's own file has no buttons (user, 2026-12-09); the note
                      says why. A registered one is like any other sheet (user, 2026-12-27). */}
                  {s.manual && !s.registered && (
                    <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                      manually added
                    </Text>
                  )}
                  {/* Organiser-tier on the server. The same pair for a sheet the bot made and
                      one somebody registered (user, 2026-12-27). */}
                  {editable && canManage && (!s.manual || s.registered) && !s.matching && (
                    <SheetActions
                      name={s.name}
                      onUnlink={() => takeSheet.mutate({ puzzleId: puzzle.id, sheetId: s.id, unlink: true })}
                      onDelete={() => setDeleteSheet(s)}
                    />
                  )}
                </Group>
              );
            })}
            {editable && !puzzle.solved && (
              <Group gap="xs" wrap="nowrap">
                <TextInput
                  placeholder="New sheet name (optional)"
                  value={sheetName}
                  onChange={(e) => setSheetName(e.currentTarget.value)}
                  onKeyDown={(e) => e.key === "Enter" && submitSheet()}
                  style={{ flex: 1 }}
                />
                <Button
                  variant="light"
                  leftSection={<IconPlus size={14} />}
                  onClick={submitSheet}
                  loading={addSheet.isPending}
                >
                  Add
                </Button>
              </Group>
            )}
          </Stack>

          <Divider label="Notes" labelPosition="left" />
          <ScrollArea.Autosize mah={300}>
            <Stack gap="xs">
              {puzzle.notes.length === 0 && (
                <Text c="dimmed" size="sm">
                  No notes yet.
                </Text>
              )}
              {puzzle.notes.map((note, i) => (
                <Group key={`${i}-${note}`} justify="space-between" wrap="nowrap" align="flex-start">
                  <Box style={{ flex: 1, minWidth: 0 }}>
                    <DiscordMarkdown text={note} />
                  </Box>
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    onClick={() => setEraseIndex(i + 1)}
                    aria-label="Delete note"
                  >
                    <IconTrash size={14} />
                  </ActionIcon>
                </Group>
              ))}
            </Stack>
          </ScrollArea.Autosize>

          <Textarea
            placeholder="Add a note…"
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            autosize
            minRows={2}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submitNote();
            }}
          />
          {add.isError && (
            <Text c="red" size="xs">
              {(add.error as Error).message}
            </Text>
          )}
          <Button leftSection={<IconSend size={16} />} onClick={submitNote} loading={add.isPending} disabled={!text.trim()}>
            Add note
          </Button>

          {/* Target puzzles (meta/capstone/runaround) can't be deleted directly —
              it would orphan the owning tag group. The server rejects it too. */}
          {editable && canManage && !puzzle.rounds.some((r) => r.is_target_of) && (
            <>
              <Divider />
              <Button
                color="red"
                variant="light"
                leftSection={<IconTrash size={16} />}
                onClick={() => setDeleteOpen(true)}
              >
                Delete puzzle…
              </Button>
            </>
          )}

          <ConfirmModal
            opened={eraseIndex !== null}
            onClose={() => setEraseIndex(null)}
            onConfirm={() => {
              if (eraseIndex !== null) {
                erase.mutate({ puzzleId: puzzle.id, index: eraseIndex }, { onError: notifyError });
              }
              setEraseIndex(null);
            }}
            title="Delete note"
            message="Delete this note?"
            confirmLabel="Delete"
            confirmColor="red"
          />

          <DeleteSheetModal
            sheet={deleteSheet}
            onClose={() => setDeleteSheet(null)}
            onConfirm={(sheetId) => takeSheet.mutate({ puzzleId: puzzle.id, sheetId, unlink: false })}
          />

          <SolveModal
            puzzle={solveOpen ? puzzle : null}
            uid={uid}
            onClose={() => setSolveOpen(false)}
            onReopen={(id) => {
              if (id !== puzzle.id) return false; // the drawer has moved to another puzzle
              setSolveOpen(true);
              return true;
            }}
          />

          <TypedConfirmModal
            opened={deleteMinisOpen}
            onClose={() => setDeleteMinisOpen(false)}
            onConfirm={runDeleteMinis}
            title={`Delete the minis of "${puzzle.name}"`}
            confirmPhrase={puzzle.name}
            confirmLabel="Delete all minis"
          >
            <Text size="sm" c="red">
              ⚠️ This permanently deletes every mini of this puzzle, with its Discord thread and Google sheet tab.
              This cannot be undone.
            </Text>
          </TypedConfirmModal>

          <TypedConfirmModal
            opened={deleteOpen}
            onClose={() => setDeleteOpen(false)}
            onConfirm={runDeletePuzzle}
            title={`Delete "${puzzle.name}"`}
            confirmPhrase={puzzle.name}
            confirmLabel="Delete puzzle"
          >
            <Text size="sm" c="red">
              ⚠️ This permanently deletes the puzzle&rsquo;s Discord {parent ? "thread" : "channel"} and Google sheet tab.
              This cannot be undone.
            </Text>
          </TypedConfirmModal>
        </Stack>
      )}
      {channelClash.modal}
    </Drawer>
  );
}
