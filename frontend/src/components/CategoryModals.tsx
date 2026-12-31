import { useState } from "react";
import { Alert, Button, Checkbox, Group, List, Loader, Modal, Select, Stack, Text } from "@mantine/core";
import {
  ApiError,
  useConsolidateCategory,
  useExtractCategory,
  useExtractCategoryPreview,
} from "../api";
import type { BoardGroup } from "../types";
import { trackInToast } from "../lib/progressToast";
import { showSheetWarning } from "../util";
import { isRealGroup } from "../lib/placements";
import { sheetsFoldCarries } from "../lib/groupFile";

/**
 * Arrange-view dialogs that give a meta its own Discord category, or fold it
 * back into another group's category. Dashboard twins of
 * !extract_target_to_category and !consolidate_to; both say exactly what will
 * happen before anything moves. Mounted only while in use (see Lingering).
 */

function NameList({ items }: { items: { id: number; name: string }[] }) {
  return (
    <List size="sm" spacing={2} withPadding>
      {items.map((p) => (
        <List.Item key={p.id}>{p.name}</List.Item>
      ))}
    </List>
  );
}

export function ExtractCategoryModal({
  group,
  opened,
  uid,
  onClose,
}: {
  group: BoardGroup;
  opened: boolean;
  uid: string;
  onClose: () => void;
}) {
  const preview = useExtractCategoryPreview(group.tag_group_id, true);
  const extract = useExtractCategory(uid);
  const p = preview.data;
  const noSlot = p != null && p.free_category_slots <= 0;
  const blocked = p == null || p.own_category || noSlot;
  // Its sheet is in a file it shares with other groups: it can have a file of
  // its own too. Only when asked, because its link changes.
  const sharing = (group.file_groups ?? []).filter((name) => name !== group.name);
  // Or it has no file at all: its target was promoted where it was, a tab in
  // the hunt's spreadsheet, and stays there unless asked.
  const target = group.puzzles.find((pz) => pz.id === group.target_puzzle_id);
  const targetIsHuntTab = !group.file_url && target?.sheet_file?.kind === "hunt" && !target.solved;
  const canOwnFile = sharing.length > 0 || targetIsHuntTab;
  const [ownFile, setOwnFile] = useState(false);

  // Closes on confirm; a toast follows the move (lib/progressToast).
  function confirm() {
    const wantFile = ownFile && canOwnFile;
    onClose();
    void trackInToast({
      pending: `Moving "${group.name}" into its own category…`,
      run: () => extract.mutateAsync({ tagGroupId: group.tag_group_id, ownFile: wantFile }),
      done: (data) => {
        const moved = `Moved "${group.name}" into its own category "${data.category_name}".`;
        if (!data.own_file) return { message: moved };
        return data.own_file.ok
          ? { message: `${moved} It has a spreadsheet of its own too.` }
          : {
              message: `${moved} Its sheet stays where it is: ${data.own_file.message ?? data.own_file.error}`,
              color: "yellow" as const,
              autoClose: 10000,
            };
      },
      failed: (reason) => `Couldn't move "${group.name}" into its own category: ${reason}`,
    }).then(showSheetWarning);
  }

  return (
    <Modal opened={opened} onClose={onClose} title={`Give "${group.name}" its own category`} centered size="lg">
      {preview.isLoading ? (
        <Group justify="center" p="md">
          <Loader size="sm" />
        </Group>
      ) : preview.isError || p == null ? (
        <Alert color="red">
          {preview.error instanceof Error ? preview.error.message : "Couldn't load what would move."}
        </Alert>
      ) : (
        <Stack gap="sm">
          {p.own_category ? (
            <Alert color="blue">This group already has its own Discord category.</Alert>
          ) : (
            <>
              <Text size="sm">
                This creates a new Discord category named after <b>{group.name}</b>, with the same
                permissions as the hunt's own category, with a general chat for the group (the one it
                has, or a new one), and moves these channels into it:
              </Text>
              <NameList items={p.moving} />
              {p.staying.length > 0 && (
                <>
                  <Text size="sm">
                    These stay where they are, because they also feed another group or are a
                    meta themselves:
                  </Text>
                  <NameList items={p.staying} />
                </>
              )}
              <Text size="sm">
                The group, its puzzles and its spreadsheets are unchanged — only where the channels
                sit in Discord. It uses one of the server's category slots (Discord allows 50 per
                server):{" "}
                <b>
                  {p.free_category_slots} free
                </b>
                . You can undo it later with <i>Fold into another category…</i>
              </Text>
              {noSlot && (
                <Alert color="red">
                  No category slots are free on this server, so this can't be done right now.
                </Alert>
              )}
              {canOwnFile && (
                <Checkbox
                  size="sm"
                  checked={ownFile}
                  onChange={(e) => setOwnFile(e.currentTarget.checked)}
                  label={`Give it a spreadsheet of its own too. Its sheet is ${
                    sharing.length > 0
                      ? `in a file it shares with ${sharing.join(", ")}`
                      : "a tab in the hunt's spreadsheet"
                  }: its target puzzle's tab moves into a new file and its link changes.`}
                />
              )}
            </>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={confirm} disabled={blocked}>
              Move to own category
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}

export function FoldCategoryModal({
  group,
  opened,
  groups,
  uid,
  onClose,
  overflowDestination = null,
  onOverflow,
}: {
  group: BoardGroup;
  opened: boolean;
  /** Every board group; the destination choices are drawn from these. */
  groups: BoardGroup[];
  uid: string;
  onClose: () => void;
  /** The destination the server just refused as overflowing: the dialog opens
   *  on it, already asking "Fold anyway". Give the dialog a `key` that changes
   *  with this, so a reopen starts from it. */
  overflowDestination?: string | null;
  /** The server refused this destination as overflowing: reopen to ask. */
  onOverflow: (destination: string) => void;
}) {
  const fold = useConsolidateCategory(uid);
  const [destination, setDestination] = useState<string | null>(overflowDestination);
  // The destination the server said would overflow; while it is the one chosen
  // the button is "Fold anyway" and sends with force.
  const [warnedFor] = useState<string | null>(overflowDestination);
  const overflowWarned = destination != null && destination === warnedFor;

  const options = groups
    .filter((g) => g.tag_group_id !== group.tag_group_id && isRealGroup(g) && g.group_code)
    .map((g) => ({ value: String(g.tag_group_id), label: g.name }));
  const destName = options.find((o) => o.value === destination)?.label;
  // Where the destination group has a file, the fold carries sheets into it.
  const [movePlaced, setMovePlaced] = useState(false);
  const destGroup = groups.find((g) => String(g.tag_group_id) === destination) ?? null;
  const carried = destGroup ? sheetsFoldCarries(group, destGroup, movePlaced) : [];
  const placedToo = destGroup ? sheetsFoldCarries(group, destGroup, true).length : 0;
  const placedElsewhere = destGroup ? placedToo - sheetsFoldCarries(group, destGroup, false).length : 0;

  // Closes on confirm; a toast follows the fold (lib/progressToast). Only the
  // server knows whether the destination overflows, so that refusal reopens
  // this dialog on the "Fold anyway" question.
  function confirm() {
    if (destination == null) return;
    const dest = destination;
    const into = destName ?? "another group";
    const force = overflowWarned;
    onClose();
    void trackInToast({
      pending: `Folding "${group.name}" into "${into}"'s category…`,
      run: () =>
        fold.mutateAsync({
          tagGroupId: group.tag_group_id,
          destinationTagGroupId: Number(dest),
          force,
          movePlacedSheets: movePlaced,
        }),
      done: (data) => ({
        message:
          `Folded "${group.name}" into "${data.destination_name}"'s category.` +
          (data.sheets > 0
            ? ` ${data.sheets} sheet${data.sheets === 1 ? " is" : "s are"} moving into its file; ` +
              "the summary is posted in the hunt's general channel."
            : ""),
      }),
      failed: (reason, e) => {
        if (e instanceof ApiError && e.slug === "would_overflow") {
          onOverflow(dest);
          return null;
        }
        return `Couldn't fold "${group.name}" into "${into}"'s category: ${reason}`;
      },
    }).then(showSheetWarning);
  }

  return (
    <Modal opened={opened} onClose={onClose} title={`Fold "${group.name}" into another category`} centered size="lg">
      <Stack gap="sm">
        <Text size="sm">
          This deletes <b>{group.name}</b>'s own Discord category and moves all of its channels
          into the category of the group you pick. Its general chat moves too if anybody has posted
          in it; an unused one is deleted. The group itself and its puzzles are unchanged,
          only where the channels sit in Discord. It frees one of the server's category slots.
        </Text>
        <Select
          label="Fold into"
          placeholder="Pick a group"
          data={options}
          value={destination}
          onChange={setDestination}
          searchable
          nothingFoundMessage="No other groups"
          comboboxProps={{ withinPortal: true }}
        />
        {destGroup?.file_url && (carried.length > 0 || placedElsewhere > 0) && (
          <Alert color="orange" title="Sheets move too">
            <Stack gap={6}>
              <Text size="sm">
                <b>{destName}</b> has a spreadsheet of its own, so{" "}
                {carried.length > 0 ? (
                  <>
                    <b>
                      {carried.length} sheet{carried.length === 1 ? "" : "s"}
                    </b>{" "}
                    of {group.name} become{carried.length === 1 ? "s a tab" : " tabs"} in it and{" "}
                    {carried.length === 1 ? "its link changes" : "their links change"}.
                  </>
                ) : (
                  <>no sheet moves unless you tick the box below.</>
                )}{" "}
                Each old place keeps a "Moved" note for an hour.
              </Text>
              {placedElsewhere > 0 && (
                <Checkbox
                  size="xs"
                  checked={movePlaced}
                  onChange={(e) => setMovePlaced(e.currentTarget.checked)}
                  label={`Also move the ${placedElsewhere} sheet${placedElsewhere === 1 ? "" : "s"} already in another file (${placedElsewhere === 1 ? "its link changes" : "their links change"} too)`}
                />
              )}
            </Stack>
          </Alert>
        )}
        {overflowWarned && destName && (
          <Alert color="orange">
            <b>{destName}</b>'s category would go over its size limit, so it will split into an
            extra category — that uses a category slot and reduces the saving. Fold anyway?
          </Alert>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            color={overflowWarned ? "orange" : "red"}
            onClick={confirm}
            disabled={destination == null}
          >
            {overflowWarned ? "Fold anyway" : "Fold into category"}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
