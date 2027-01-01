import { useState } from "react";
import { Button, Modal, Radio, Stack, Text } from "@mantine/core";
import type { BoardGroup } from "../types";
import { useChangeTypePreview } from "../api";
import {
  CHAT_USED_NOTE, chosenOnTarget, deleteTargetOption, deleteTargetWarning, keepOnlyNote,
  keepTargetOption, toGroupMessage, type OnTarget,
} from "../lib/changeType";
import { groupTarget } from "../lib/groupTarget";

/**
 * Confirm making a group with a target a plain Group, asking what happens to that
 * puzzle: kept in the group (the default) or deleted. Delete is offered only once the
 * server has said it may be.
 */
export function ChangeToGroupModal({
  group,
  opened,
  onClose,
  onConfirm,
}: {
  group: BoardGroup;
  opened: boolean;
  onClose: () => void;
  /** *target*: the puzzle the choice was made about (null: none was named). */
  onConfirm: (onTarget: OnTarget, target: { id: number; name: string } | null) => void;
}) {
  const preview = useChangeTypePreview(group.tag_group_id);
  // The puzzle Delete was picked for, so the choice lapses if the target changes.
  const [deleteId, setDeleteId] = useState<number | null>(null);
  // A failed re-check may be about to say otherwise: treat it as not known.
  const data = preview.isError ? undefined : preview.data;
  const target = data?.target ?? null;
  const name = target?.name ?? groupTarget(group)?.name ?? "its puzzle";
  const onTarget = chosenOnTarget(deleteId, data);
  const deleting = onTarget === "delete";
  const note = keepOnlyNote(name, { data, failed: preview.isError });

  return (
    <Modal opened={opened} onClose={onClose} title="Change type to Group" centered>
      <Stack>
        <Text size="sm">{toGroupMessage(group.name, group.own_category === true)}</Text>
        <Radio.Group
          value={onTarget}
          onChange={(v) => setDeleteId(v === "delete" ? target?.id ?? null : null)}
        >
          <Stack gap="xs">
            <Radio value="keep" label={keepTargetOption(name)} />
            {note === null && (
              <Radio
                value="delete"
                label={deleteTargetOption(name)}
                description={data?.target_chat_used ? CHAT_USED_NOTE : undefined}
              />
            )}
          </Stack>
        </Radio.Group>
        {note !== null && <Text size="sm" c="dimmed">{note}</Text>}
        {deleting && (
          <Text size="sm" c="red">{deleteTargetWarning(name, data?.target_chat_used === true)}</Text>
        )}
        {/* A long name wraps: the button names what it deletes, in full. */}
        <Button
          color={deleting ? "red" : "grape"}
          h="auto"
          mih={36}
          py={6}
          styles={{ label: { whiteSpace: "normal" } }}
          onClick={() => onConfirm(onTarget, target)}
        >
          {deleting ? `Delete ${name} and change type` : "Change type"}
        </Button>
      </Stack>
    </Modal>
  );
}
