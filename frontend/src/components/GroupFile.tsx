// Where a puzzle's sheet lives, and a group's file (sheet engine stage 4).
// The rules are in lib/groupFile.ts; the server's twins are !move_sheet_to,
// !own_file and !collect_sheets.
import { useState } from "react";
import { ActionIcon, Anchor, Badge, Button, Group, List, Modal, Select, Stack, Text, Tooltip } from "@mantine/core";
import { IconFileSpreadsheet } from "@tabler/icons-react";
import { useCollectSheets, useMoveSheet, useOwnFile } from "../api";
import { fileLabel, groupCanHaveFile, moveTargets, sheetsToCollect } from "../lib/groupFile";
import { trackInToast } from "../lib/progressToast";
import type { BoardGroup, Puzzle } from "../types";
import { relativeTime } from "../util";

// Mantine's List puts the bullet inside the item and lets the text take the full
// width beside it, so a long item runs past the dialog's edge. With the bullet in
// the list's own padding the text has exactly the width that is left.
const POINTS = {
  size: "sm",
  spacing: 4,
  withPadding: true,
  styles: { root: { listStylePosition: "outside" } },
} as const;

function plural(n: number, one: string): string {
  return `${n} ${one}${n === 1 ? "" : "s"}`;
}

/** The drawer's line saying where this puzzle's sheet is, with the one move that applies. */
export function SheetPlaceSection({
  puzzle,
  uid,
  editable,
  hasFolder,
}: {
  puzzle: Puzzle;
  uid: string;
  editable: boolean;
  /** The hunt has a Drive folder. Without one no puzzle can have a file, so there are no moves. */
  hasFolder: boolean;
}) {
  const place = puzzle.sheet_file ?? null;
  const move = useMoveSheet(uid);
  const back = useOwnFile(uid);
  const [moveOpen, setMoveOpen] = useState(false);
  const [backOpen, setBackOpen] = useState(false);
  const groups = moveTargets(puzzle);
  const [into, setInto] = useState<string | null>(groups[0] ? String(groups[0].id) : null);
  if (!place) return null;
  const chosen = groups.find((g) => String(g.id) === into) ?? groups[0];
  const fileNames = place.groups.map((g) => g.name);
  const extras = puzzle.sheets.length;
  const minis = puzzle.mini_puzzles.length;
  const carried = [
    extras > 0 ? plural(extras, "extra sheet") : null,
    minis > 0 ? plural(minis, "subpuzzle tab") : null,
  ].filter(Boolean).join(" and ");
  // A group's target stays in its group's file: the file is the group's because it is in it.
  const isTargetHere = puzzle.rounds.some((r) => r.is_target_of && place.groups.some((g) => g.id === r.id));
  const canMove = editable && hasFolder && !puzzle.solved;

  // Both dialogs close on confirm; a toast follows the move (lib/progressToast).
  function confirmMove() {
    if (!chosen) return;
    const name = chosen.name;
    setMoveOpen(false);
    void trackInToast({
      pending: `Moving "${puzzle.name}"'s sheet into ${name}'s file…`,
      run: () => move.mutateAsync({ puzzleId: puzzle.id, tagGroupId: chosen.id }),
      done: (data) => ({
        message: data.file_made
          ? `Moved "${puzzle.name}"'s sheet. ${name}'s own file is now the group's file.`
          : `Moved "${puzzle.name}"'s sheet into ${name}'s file.`,
      }),
      failed: (reason) => `Couldn't move "${puzzle.name}"'s sheet: ${reason}`,
    });
  }

  function confirmBack() {
    setBackOpen(false);
    void trackInToast({
      pending: `Giving "${puzzle.name}" its own file…`,
      run: () => back.mutateAsync(puzzle.id),
      done: () => ({ message: `"${puzzle.name}" has its own file again.` }),
      failed: (reason) => `Couldn't give "${puzzle.name}" its own file: ${reason}`,
    });
  }

  return (
    <>
      <Group justify="space-between" gap="xs">
        <Group gap={6} wrap="nowrap">
          <IconFileSpreadsheet size={16} />
          {place.kind === "group" ? (
            <Tooltip label={`In ${fileLabel(fileNames, false)}`} disabled={fileNames.length < 3} withArrow>
              <Text size="sm">In {fileLabel(fileNames, true)}</Text>
            </Tooltip>
          ) : place.kind === "own" ? (
            <Text size="sm">In a file of its own</Text>
          ) : (
            <Text size="sm">A tab in the hunt's spreadsheet</Text>
          )}
        </Group>
        {canMove && place.kind === "group" && !isTargetHere && (
          <Button variant="light" size="xs" onClick={() => setBackOpen(true)}>
            Give it its own file again…
          </Button>
        )}
        {canMove && place.kind !== "group" && groups.length > 0 && (
          <Button variant="light" size="xs" onClick={() => setMoveOpen(true)}>
            Move sheet into a group's file…
          </Button>
        )}
      </Group>

      <Modal opened={moveOpen} onClose={() => setMoveOpen(false)} title={`Move sheet: ${puzzle.name}`} centered>
        <Stack gap="sm">
          {groups.length > 1 ? (
            <Select
              label="Into the file of"
              data={groups.map((g) => ({ value: String(g.id), label: g.name }))}
              value={into}
              onChange={setInto}
              allowDeselect={false}
              comboboxProps={{ withinPortal: true }}
            />
          ) : (
            <Text size="sm">Into <b>{chosen?.name}</b>'s file.</Text>
          )}
          <List {...POINTS}>
            <List.Item><b>Its link will change.</b> Discord and this dashboard get the new link at once.</List.Item>
            <List.Item>
              {place.kind === "own"
                ? "The old file keeps a \"Moved\" note with the new link for an hour, then it is deleted."
                : "The hunt's spreadsheet keeps a \"Moved\" tab with the new link for an hour."}
            </List.Item>
            <List.Item>Anyone with Puzzle Chat has their open tab sent on.</List.Item>
            {carried && <List.Item>{carried} go with it.</List.Item>}
            <List.Item>If the group has no file yet, its target puzzle's own file becomes the group's file.</List.Item>
          </List>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setMoveOpen(false)}>Cancel</Button>
            <Button onClick={confirmMove} disabled={!chosen}>Move sheet</Button>
          </Group>
        </Stack>
      </Modal>

      <Modal opened={backOpen} onClose={() => setBackOpen(false)} title={`Own file again: ${puzzle.name}`} centered>
        <Stack gap="sm">
          <List {...POINTS}>
            <List.Item><b>Its link will change.</b> Discord and this dashboard get the new link at once.</List.Item>
            <List.Item>The group's file keeps a "Moved" tab with the new link for an hour.</List.Item>
            <List.Item>It stays in its own file from now on, whatever it is tagged onto.</List.Item>
            {carried && <List.Item>{carried} go with it.</List.Item>}
          </List>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setBackOpen(false)}>Cancel</Button>
            <Button onClick={confirmBack}>Give it its own file</Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

/** Confirm for the group menu's "Collect this group's sheets…". */
export function CollectSheetsModal({
  group,
  uid,
  onClose,
}: {
  group: BoardGroup | null;
  uid: string;
  onClose: () => void;
}) {
  const collect = useCollectSheets(uid);
  const moving = group ? sheetsToCollect(group) : [];
  const n = moving.length;
  const possible = group ? groupCanHaveFile(group) : false;
  const sharing = (group?.file_groups ?? []).filter((name) => name !== group?.name);

  // Closes on confirm. The server does the work in the background: the board
  // follows each sheet, and the summary is posted in the hunt's general channel.
  function confirm() {
    if (!group) return;
    const name = group.name;
    const id = group.tag_group_id;
    onClose();
    void trackInToast({
      pending: `Starting to collect ${name}'s sheets…`,
      run: () => collect.mutateAsync(id),
      done: (data) => ({
        message:
          `Collecting ${plural(data.sheets, "sheet")} into ${name}'s file. ` +
          "They move one at a time; the summary is posted in the hunt's general channel.",
        color: "blue" as const,
        autoClose: 10000,
      }),
      failed: (reason) => `Couldn't collect ${name}'s sheets: ${reason}`,
    });
  }

  return (
    <Modal opened={group !== null} onClose={onClose} title={group ? `Collect ${group.name}'s sheets` : ""} centered>
      {group && (
        <Stack gap="sm">
          <Text size="sm">
            Puts every puzzle in <b>{group.name}</b> into one spreadsheet, as tabs.
            {group.file_url
              ? " The group already has a file."
              : ` ${group.name}'s target puzzle's own file becomes the group's file; its link stays the same.`}
            {sharing.length > 0 && ` It shares that file with ${sharing.join(", ")}.`}
          </Text>
          {!possible && (
            <Text size="sm" c="red">
              {group.name}'s target puzzle is a tab in the hunt's spreadsheet, not a file, so the group can't
              have a file.
            </Text>
          )}
          <Badge color="orange" variant="light" size="lg" tt="none">
            {plural(n, "link")} will change
          </Badge>
          <Text size="sm" c="dimmed" lineClamp={2}>
            {moving.map((p) => p.name).join(", ")}
          </Text>
          <List {...POINTS}>
            <List.Item>Each old file keeps a "Moved" note with the new link for an hour, then it is deleted.</List.Item>
            <List.Item>Anyone with Puzzle Chat has their open tabs sent on.</List.Item>
            <List.Item>New puzzles made in {group.name} become tabs there too.</List.Item>
            <List.Item>
              Solved puzzles go to the end, green. The file moves to Solved when every group in it is solved.
            </List.Item>
            <List.Item>It takes a few seconds per sheet, and carries on if you close this page.</List.Item>
          </List>
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Cancel</Button>
            <Button color="orange" onClick={confirm} disabled={n === 0 || !possible}>
              Collect {plural(n, "sheet")}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}

/** By-group board header: the group's file, and when anyone last typed in it.
 *  *compact* (a phone): the icon alone, the size of the heading's other buttons,
 *  so the group's name and code keep the room. */
export function GroupFileLink({ group, compact = false }: { group: BoardGroup; compact?: boolean }) {
  if (!group.file_url) return null;
  const names = group.file_groups ?? [];
  const tip = names.length > 1 ? `${fileLabel(names, false)}` : "This group's spreadsheet";
  if (compact) {
    return (
      <ActionIcon
        component="a"
        href={group.file_url}
        target="_blank"
        variant="subtle"
        color="gray"
        mr="sm"
        onClick={(e) => e.stopPropagation()}
        data-tip={tip}
        aria-label="Group file"
      >
        <IconFileSpreadsheet size={16} />
      </ActionIcon>
    );
  }
  return (
    <Group gap={4} wrap="nowrap" mr="sm" onClick={(e) => e.stopPropagation()}>
      <IconFileSpreadsheet size={16} />
      <Tooltip label={tip} withArrow>
        <Anchor href={group.file_url} target="_blank" size="sm">
          Group file
        </Anchor>
      </Tooltip>
      {group.file_edit_at && (
        <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
          edited {relativeTime(group.file_edit_at)}
        </Text>
      )}
    </Group>
  );
}
