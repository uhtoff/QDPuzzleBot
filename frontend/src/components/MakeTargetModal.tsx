import { useState } from "react";
import { Button, Modal, Radio, Select, Stack, Text } from "@mantine/core";
import type { BoardGroup, Puzzle } from "../types";
import { DEFAULT_PROMOTE_TYPE, hasTarget, tagResetNote, targetKind } from "../lib/makeTarget";
import { groupTarget } from "../lib/groupTarget";

export type OldTarget = "keep" | "remove";

const TYPE_OPTIONS = [
  { value: "Metapuzzle", label: "Meta" },
  { value: "Capstone", label: "Capstone" },
  { value: "Runaround", label: "Runaround" },
];

/**
 * Confirm "make this the group's target". A bare Group asks which type; a
 * group that already has a target asks whether the outgoing target stays a
 * member (default) or leaves the group.
 */
export function MakeTargetModal({
  group,
  puzzle,
  opened,
  loading,
  onClose,
  onConfirm,
}: {
  group: BoardGroup;
  puzzle: Puzzle;
  opened: boolean;
  loading: boolean;
  onClose: () => void;
  onConfirm: (choice: { type: string | null; oldTarget: OldTarget }) => void;
}) {
  const swap = hasTarget(group);
  const kind = targetKind(group.group_type) ?? "meta";
  const old = groupTarget(group);
  const oldName = old?.name ?? "the current target";
  const resetNote = tagResetNote(group.name, group.group_type);
  const [type, setType] = useState<string>(DEFAULT_PROMOTE_TYPE);
  const [oldTarget, setOldTarget] = useState<OldTarget>("keep");

  return (
    <Modal opened={opened} onClose={onClose} title={swap ? `Make this the ${kind}` : `Make this the ${targetKind(type) ?? "target"}`} centered>
      <Stack>
        <Text size="sm">
          {swap
            ? `Make "${puzzle.name}" the ${kind} of ${group.name}? ${oldName} becomes an ordinary puzzle; nothing is deleted.`
            : `Make "${puzzle.name}" the target of ${group.name}? Nothing is deleted.`}
        </Text>
        {swap && resetNote && <Text size="sm">{resetNote}</Text>}
        {!swap && (
          <Select
            label="Type"
            data={TYPE_OPTIONS}
            value={type}
            onChange={(v) => setType(v ?? DEFAULT_PROMOTE_TYPE)}
            allowDeselect={false}
          />
        )}
        {swap && (
          <Radio.Group value={oldTarget} onChange={(v) => setOldTarget(v as OldTarget)}>
            <Stack gap="xs">
              <Radio value="keep" label={`Keep ${oldName} in ${group.name}`} />
              <Radio value="remove" label={`Remove ${oldName} from ${group.name}`} />
            </Stack>
          </Radio.Group>
        )}
        <Button
          color="grape"
          loading={loading}
          onClick={() => onConfirm({ type: swap ? null : type, oldTarget })}
        >
          Confirm
        </Button>
      </Stack>
    </Modal>
  );
}
