import { useState } from "react";
import { Button, Group, Modal, Select, Stack, Text } from "@mantine/core";
import type { RoleChoice } from "../types";

/**
 * Pick a hunt's new team role from the server's roles, so a typo can't make one.
 * `joinNote` says what happens to the person doing it (added, or deliberately not).
 */
export function ChangeRoleModal({
  opened,
  onClose,
  onConfirm,
  huntName,
  currentRole,
  roles,
  loading,
  failed,
  joinNote,
}: {
  opened: boolean;
  onClose: () => void;
  onConfirm: (role: RoleChoice) => void;
  huntName?: string;
  currentRole: string | null;
  roles: RoleChoice[] | undefined;
  loading: boolean;
  /** The role list could not be fetched. */
  failed: boolean;
  joinNote: string;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const role = roles?.find((r) => r.id === picked);
  const close = () => {
    setPicked(null);
    onClose();
  };

  return (
    <Modal opened={opened} onClose={close} title={huntName ? `Change role: ${huntName}` : "Change role"} centered>
      <Stack gap="sm">
        <Text size="sm">
          {currentRole ? `Now gated to @${currentRole}.` : "Now open to everyone on the server, or its role is gone."}
        </Text>
        {failed && <Text size="sm" c="red">Could not load the server's roles.</Text>}
        <Select
          label="New team role"
          placeholder={roles ? "Pick a role" : "Loading…"}
          searchable
          nothingFoundMessage="No role by that name"
          value={picked}
          onChange={setPicked}
          data={(roles ?? []).map((r) => ({
            value: r.id,
            label: `${r.name} (${r.members === 1 ? "1 member" : `${r.members} members`})`
              + (r.name === currentRole ? ", current: re-applies it" : ""),
          }))}
        />
        <Text size="sm" c="dimmed">
          {joinNote} Nobody is copied from the old role. Permissions added to the hunt's categories
          by hand are replaced.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>Cancel</Button>
          <Button
            disabled={!role}
            loading={loading}
            onClick={() => {
              if (role) {
                onConfirm(role);
                setPicked(null);
              }
            }}
          >
            Change role
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
