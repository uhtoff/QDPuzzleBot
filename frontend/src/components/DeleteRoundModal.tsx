import { Group, Radio, Text } from "@mantine/core";
import { TypedConfirmModal } from "./TypedConfirmModal";
import type { BoardGroup } from "../types";
import {
  deleteGroupAllLabel, deleteGroupConsequence, deleteGroupHeading, deleteGroupKeepLabel,
} from "../lib/deleteRound";

/**
 * The type-to-confirm modal for deleting a TagGroup, with the keep-or-delete
 * puzzles choice and the consequence warning for each branch.
 *
 * Shared because the board and the drag board each had their own copy and the
 * warning copy had already drifted apart -- the drag board's "keep" branch had
 * lost the detail about targetless groups and about where the surviving
 * channels go, which is exactly the text a user needs before confirming
 * something irreversible.
 */
export function DeleteRoundModal({
  opened,
  onClose,
  onConfirm,
  group,
  loading = false,
  deleteAllPuzzles,
  onDeleteAllPuzzlesChange,
}: {
  opened: boolean;
  onClose: () => void;
  onConfirm: () => void;
  /** The group being deleted: the consequence text names its target and counts. */
  group: BoardGroup;
  loading?: boolean;
  deleteAllPuzzles: boolean;
  onDeleteAllPuzzlesChange: (value: boolean) => void;
}) {
  const name = group.name;
  // Null when a full delete would remove nothing more than keeping the puzzles
  // (every other member is shared or another group's target): no choice then.
  const allLabel = deleteGroupAllLabel(group);
  const deleteAll = allLabel !== null && deleteAllPuzzles;

  return (
    <TypedConfirmModal
      opened={opened}
      onClose={onClose}
      onConfirm={onConfirm}
      title={`Delete group "${name}"`}
      confirmPhrase={name}
      confirmLabel={`Delete group`}
      loading={loading}
    >
      {allLabel === null ? (
        <Text size="sm" fw={500}>{deleteGroupHeading(group)}</Text>
      ) : (
        <Radio.Group
          value={deleteAll ? "all" : "keep"}
          onChange={(v) => onDeleteAllPuzzlesChange(v === "all")}
          label={deleteGroupHeading(group)}
        >
          <Group mt="xs">
            <Radio value="keep" label={deleteGroupKeepLabel(group)} />
            <Radio value="all" label={allLabel} />
          </Group>
        </Radio.Group>
      )}
      <Text size="sm" c="red" mt="xs">
        ⚠️ {deleteGroupConsequence(group, deleteAll)}
      </Text>
    </TypedConfirmModal>
  );
}
