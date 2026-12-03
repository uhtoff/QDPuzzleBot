import { useState } from "react";
import { Alert, Button, Group, List, Loader, Modal, Select, Stack, Text } from "@mantine/core";
import {
  ApiError,
  useConsolidateCategory,
  useExtractCategory,
  useExtractCategoryPreview,
} from "../api";
import type { BoardGroup } from "../types";
import { trackInToast } from "../lib/progressToast";
import { isRealGroup } from "../lib/placements";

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

  // Closes on confirm; a toast follows the move (lib/progressToast).
  function confirm() {
    onClose();
    void trackInToast({
      pending: `Moving "${group.name}" into its own category…`,
      run: () => extract.mutateAsync(group.tag_group_id),
      done: (data) => ({ message: `Moved "${group.name}" into its own category "${data.category_name}".` }),
      failed: (reason) => `Couldn't move "${group.name}" into its own category: ${reason}`,
    });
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
                permissions as the hunt's own category, and moves these channels into it:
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
        fold.mutateAsync({ tagGroupId: group.tag_group_id, destinationTagGroupId: Number(dest), force }),
      done: (data) => ({ message: `Folded "${group.name}" into "${data.destination_name}"'s category.` }),
      failed: (reason, e) => {
        if (e instanceof ApiError && e.slug === "would_overflow") {
          onOverflow(dest);
          return null;
        }
        return `Couldn't fold "${group.name}" into "${into}"'s category: ${reason}`;
      },
    });
  }

  return (
    <Modal opened={opened} onClose={onClose} title={`Fold "${group.name}" into another category`} centered size="lg">
      <Stack gap="sm">
        <Text size="sm">
          This deletes <b>{group.name}</b>'s own Discord category and moves all of its channels
          into the category of the group you pick. The group itself, its puzzles and its
          spreadsheets are unchanged — only where the channels sit in Discord. It frees one of the
          server's category slots.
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
