import { useMemo, useState } from "react";
import { Button, Group, Menu, Modal, Select, Stack } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useDisclosure } from "@mantine/hooks";
import { IconChevronDown, IconPlus } from "@tabler/icons-react";
import type { HuntDetail } from "../types";
import { useCreateMeta, useCreatePuzzle, type MetaType } from "../api";
import { sheetChoicesForNewTarget } from "../lib/groupFile";
import { notifyError } from "../util";
import { useChannelClashPrompt } from "./ChannelClashPrompt";
import { NameListField } from "./NameListField";
import { createEach, createLabel, listSummary, planList } from "../lib/nameList";
import { trackInToast } from "../lib/progressToast";

// Sentinel dropdown value for "no meta" — sent to the API as an empty group_code.
const UNASSIGNED = "__unassigned__";

/**
 * The New group dialog's label for a create type. The value sent stays the
 * server's (CREATE_META_TYPES): "Round" is the !r-style input alias, stored as
 * a Metapuzzle whose meta is named "<group> - meta" (CREATE_META_NAME_SUFFIX).
 * It keeps the word "Round" on purpose (user, 2026-12-03), the one exception
 * to "group, not round" in dashboard wording, with the stored result spelt out.
 */
export function metaTypeLabel(type: string): string {
  return type === "Round" ? "Round (Metapuzzle, meta named \"X - meta\")" : type;
}

/**
 * The type the New group dialog starts on. A plain Group (user, 2026-12-03): a
 * round's shape is rarely known when it opens, a Group makes no meta puzzle,
 * and it can be given a type or a target later without losing anything.
 */
export const DEFAULT_CREATE_TYPE: MetaType = "Group";

interface CreateControlsProps {
  detail: HuntDetail;
  uid: string;
  /** Phone width: one "New" button whose menu offers Puzzle and Group, so it fits on
   *  the view picker's row. */
  merged?: boolean;
}

export function CreateControls({ detail, uid, merged = false }: CreateControlsProps) {
  const [puzzleOpen, puzzle] = useDisclosure(false);
  const [metaOpen, meta] = useDisclosure(false);

  // Creating a group is organiser-only (POST /hunts/<uid>/metas returns 403
  // otherwise), so don't offer the control. Creating a puzzle stays open.
  const canManage = detail.hunt.can_manage;

  const metaOptions = useMemo(
    () => [
      ...detail.board
        .filter((g) => g.group_code != null)
        .map((g) => ({ value: g.group_code as string, label: g.name })),
      { value: UNASSIGNED, label: "Unassigned (no meta)" },
    ],
    [detail.board]
  );

  // Create-meta type values come from the API (CREATE_META_TYPES); the
  // MetaType union is kept purely as a compile-time guard on the payload.
  const metaTypeOptions = useMemo(
    () => detail.meta_types.map((t) => ({ value: t, label: metaTypeLabel(t) })),
    [detail.meta_types]
  );

  const [puzzleName, setPuzzleName] = useState("");
  const [metaCode, setMetaCode] = useState<string | null>(metaOptions[0]?.value ?? UNASSIGNED);
  const [metaName, setMetaName] = useState("");
  const [metaType, setMetaType] = useState<MetaType>(DEFAULT_CREATE_TYPE);
  // Where a new TARGET puzzle's sheet goes: a spreadsheet of its own (the
  // default), or a tab in another group's. A group with no target has no
  // target sheet to place, so the choice is not offered for it.
  const sheetChoices = useMemo(() => sheetChoicesForNewTarget(detail.board), [detail.board]);
  const [sheetGroup, setSheetGroup] = useState<string>("own");
  const offersSheetChoice = metaType !== "Group" && sheetChoices.length > 0;
  const chosenSheetGroup = offersSheetChoice && sheetGroup !== "own" ? Number(sheetGroup) : null;
  // "Add several at once": the name box holds one name per line.
  const [puzzleSeveral, setPuzzleSeveral] = useState(false);
  const [metaSeveral, setMetaSeveral] = useState(false);

  // Names a list would clash with, to mark before anything is made. Ordinary
  // puzzles only: a mini's name blocks nothing (and minis are not on this list).
  const puzzleNames = useMemo(
    () => [...new Set(detail.board.flatMap((g) => g.puzzles.map((p) => p.name)))],
    [detail.board]
  );
  const groupNames = useMemo(
    () => detail.board.filter((g) => g.group_code != null).map((g) => g.name),
    [detail.board]
  );
  const puzzlePlan = useMemo(() => planList(puzzleName, puzzleNames), [puzzleName, puzzleNames]);
  const metaPlan = useMemo(() => planList(metaName, groupNames), [metaName, groupNames]);

  const createPuzzle = useCreatePuzzle(uid);
  const createMeta = useCreateMeta(uid);
  const channelClash = useChannelClashPrompt();

  // Creating takes a few seconds (Discord channel, sheet tab). Nothing needs to
  // wait for it (user, 2026-11-29): close the dialog at once and track each
  // create in its own toast, so several can be started back to back.
  // mutateAsync, not mutate: mutate's per-call callbacks only fire for the
  // latest call when several overlap.
  async function makePuzzle(name: string, code: string, acceptChannelSuffix = false) {
    const id = `create-puzzle-${Date.now()}-${Math.random()}`;
    notifications.show({ id, loading: true, message: `Making puzzle "${name}"…`,
                         autoClose: false, withCloseButton: false });
    try {
      await createPuzzle.mutateAsync({ name, metaCode: code, acceptChannelSuffix });
      notifications.update({ id, loading: false, color: "green", message: `Created puzzle "${name}"`,
                             autoClose: 4000, withCloseButton: true });
    } catch (err) {
      notifications.hide(id);
      if (!channelClash.handle(err, () => void makePuzzle(name, code, true))) {
        notifyError(new Error(`Couldn't make puzzle "${name}": ${err instanceof Error ? err.message : String(err)}`));
      }
    }
  }

  function submitPuzzle() {
    if (metaCode == null) return;
    const code = metaCode === UNASSIGNED ? "" : metaCode;
    if (puzzleSeveral) {
      const wanted = puzzlePlan.wanted;
      if (!wanted.length || puzzlePlan.tooMany) return;
      setPuzzleName("");
      setPuzzleSeveral(false);
      puzzle.close();
      // One after another, one toast for the lot. A channel name already in
      // use takes the next free -N without asking, as a `!p` list does.
      void trackInToast({
        pending: `Making ${wanted.length} puzzles…`,
        run: () => createEach(wanted, (name) =>
          createPuzzle.mutateAsync({ name, metaCode: code, acceptChannelSuffix: true })),
        done: (result) => listSummary("puzzle", result),
        failed: (reason) => reason,
      });
      return;
    }
    const name = puzzleName.trim();
    if (!name) return;
    setPuzzleName("");
    puzzle.close();
    void makePuzzle(name, code);
  }

  async function makeGroup(name: string, type: MetaType, sheetTagGroupId: number | null) {
    const id = `create-group-${Date.now()}-${Math.random()}`;
    notifications.show({ id, loading: true, message: `Making group "${name}"…`,
                         autoClose: false, withCloseButton: false });
    try {
      await createMeta.mutateAsync({ name, type, sheetTagGroupId });
      notifications.update({ id, loading: false, color: "green", message: `Created group "${name}"`,
                             autoClose: 4000, withCloseButton: true });
    } catch (err) {
      notifications.hide(id);
      notifyError(new Error(`Couldn't make group "${name}": ${err instanceof Error ? err.message : String(err)}`));
    }
  }

  function submitMeta() {
    if (metaSeveral) {
      const wanted = metaPlan.wanted;
      if (!wanted.length || metaPlan.tooMany) return;
      const type = metaType;
      const sheetTagGroupId = chosenSheetGroup;
      setMetaName("");
      setMetaSeveral(false);
      meta.close();
      void trackInToast({
        pending: `Making ${wanted.length} groups…`,
        run: () => createEach(wanted, (name) => createMeta.mutateAsync({ name, type, sheetTagGroupId })),
        done: (result) => listSummary("group", result),
        failed: (reason) => reason,
      });
      return;
    }
    const name = metaName.trim();
    if (!name) return;
    setMetaName("");
    meta.close();
    void makeGroup(name, metaType, chosenSheetGroup);
  }

  return (
    <>
      {channelClash.modal}
      {merged && canManage ? (
        <Menu position="bottom-end" withinPortal shadow="md">
          <Menu.Target>
            <Button variant="light" leftSection={<IconPlus size={16} />} rightSection={<IconChevronDown size={14} />}>
              New
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item onClick={puzzle.open}>Puzzle</Menu.Item>
            <Menu.Item onClick={meta.open}>Group</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      ) : (
        // Someone who cannot make a group has one thing to make, so no menu for it.
        <Group gap="xs">
          <Button size={merged ? "sm" : "xs"} variant="light" leftSection={<IconPlus size={14} />} onClick={puzzle.open}>
            New puzzle
          </Button>
          {canManage && (
            <Button size="xs" variant="light" color="grape" leftSection={<IconPlus size={14} />} onClick={meta.open}>
              New group
            </Button>
          )}
        </Group>
      )}

      <Modal opened={puzzleOpen} onClose={puzzle.close} title="New puzzle" centered
>
        <Stack pos="relative">
          <NameListField
            label={puzzleSeveral ? "Puzzle names" : "Puzzle name"}
            value={puzzleName}
            onChange={setPuzzleName}
            several={puzzleSeveral}
            onSeveralChange={setPuzzleSeveral}
            onSubmit={submitPuzzle}
            notes={puzzlePlan.notes}
          />
          <Select
            label="Meta"
            description="Pick a meta, or “Unassigned” to create a hunt-level puzzle in the hunt category."
            data={metaOptions}
            value={metaCode}
            onChange={setMetaCode}
            allowDeselect={false}
          />
          <Button
            onClick={() => submitPuzzle()}
            disabled={metaCode == null || (puzzleSeveral
              ? !puzzlePlan.wanted.length || puzzlePlan.tooMany
              : !puzzleName.trim())}
          >
            {createLabel("puzzle", puzzlePlan.wanted.length, puzzleSeveral)}
          </Button>
        </Stack>
      </Modal>

      <Modal opened={metaOpen} onClose={meta.close} title="New group" centered
>
        <Stack pos="relative">
          <NameListField
            label={metaSeveral ? "Group names" : "Group name"}
            description="Creates a new category with a channel and Google sheet."
            value={metaName}
            onChange={setMetaName}
            several={metaSeveral}
            onSeveralChange={setMetaSeveral}
            onSubmit={submitMeta}
            notes={metaPlan.notes}
          />
          <Select
            label="Type"
            data={metaTypeOptions}
            value={metaType}
            onChange={(v) => setMetaType((v as MetaType) ?? DEFAULT_CREATE_TYPE)}
            allowDeselect={false}
          />
          {offersSheetChoice && (
            <Select
              label="Its target puzzle's sheet"
              description="Sharing a spreadsheet keeps a cluster of groups in one file. The new group still gets its own Discord category."
              data={[
                { value: "own", label: "A spreadsheet of its own" },
                ...sheetChoices.map((c) => ({ value: String(c.groupId), label: c.label })),
              ]}
              value={sheetGroup}
              onChange={(v) => setSheetGroup(v ?? "own")}
              allowDeselect={false}
              comboboxProps={{ withinPortal: true }}
            />
          )}
          <Button color="grape" onClick={submitMeta}
            disabled={metaSeveral ? !metaPlan.wanted.length || metaPlan.tooMany : !metaName.trim()}>
            {createLabel("group", metaPlan.wanted.length, metaSeveral)}
          </Button>
        </Stack>
      </Modal>
    </>
  );
}
