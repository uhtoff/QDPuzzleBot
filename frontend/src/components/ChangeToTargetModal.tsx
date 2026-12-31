import { useState } from "react";
import { Button, Modal, Radio, Stack, Text } from "@mantine/core";
import type { BoardGroup } from "../types";
import { useChangeTypePreview } from "../api";
import {
  chosenTarget, keptMessage, keptOption, keptUnknownMessage, newOption, promoteMessage,
  type TargetChoice,
} from "../lib/changeType";

/**
 * Confirm giving a plain group a type with a target. When a puzzle with the
 * group's name is already in it (kept when the group was made plain), ask whether
 * that one is the target again (the default) or a new one is made. Opens at once:
 * confirmed before that is known, no choice is sent and the server takes the
 * kept one.
 */
export function ChangeToTargetModal({
  group,
  type,
  opened,
  onClose,
  onConfirm,
}: {
  group: BoardGroup;
  type: string;
  opened: boolean;
  onClose: () => void;
  onConfirm: (choice: TargetChoice) => void;
}) {
  const preview = useChangeTypePreview(group.tag_group_id);
  const [newPicked, setNewPicked] = useState(false);
  // A failed re-check may be about to say otherwise: treat it as not known.
  const data = preview.isError ? undefined : preview.data;
  const kept = data?.kept ?? null;
  const ownCategory = group.own_category === true;

  return (
    <Modal opened={opened} onClose={onClose} title={`Change type to ${type}`} centered>
      <Stack>
        <Text size="sm">
          {kept
            ? keptMessage(kept.name, type)
            : data
              ? promoteMessage(group.name, type, ownCategory)
              : keptUnknownMessage(group.name, type, ownCategory)}
        </Text>
        {kept && (
          <Radio.Group value={newPicked ? "new" : "kept"} onChange={(v) => setNewPicked(v === "new")}>
            <Stack gap="xs">
              <Radio value="kept" label={keptOption(kept.name, type)}
                description="It keeps its channel, sheet, answers and notes." />
              <Radio value="new" label={newOption(type)}
                description="With a Google sheet and a channel of its own." />
            </Stack>
          </Radio.Group>
        )}
        {kept && ownCategory && <Text size="sm" c="dimmed">The group's general chat stays as it is.</Text>}
        <Button color="grape" onClick={() => onConfirm(chosenTarget(newPicked, data))}>
          Change type
        </Button>
      </Stack>
    </Modal>
  );
}
