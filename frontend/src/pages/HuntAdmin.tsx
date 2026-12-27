import { useState } from "react";
import { Alert, Badge, Button, Center, Group, Loader, Stack, Table, Text, TextInput, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useHuntAdminAction, useAdminHunts, useAdminHuntRoles, useMe, type HuntAdminAction } from "../api";
import { ChangeRoleModal } from "../components/ChangeRoleModal";
import { TypedConfirmModal } from "../components/TypedConfirmModal";
import { roleErrorMessage } from "../lib/roleErrors";
import type { AdminHunt } from "../types";

type Pending = { kind: "role" | "archive" | "delete"; hunt: AdminHunt };

/**
 * For fixing a hunt you are not on the team of: team role, archive, delete. The
 * server decides which hunts are listed (all for root; otherwise those whose server
 * or hub you are an admin on). It shows nothing about a hunt's puzzles but their number.
 */
export default function HuntAdmin() {
  const isRoot = useMe().data?.is_root ?? false;
  const hunts = useAdminHunts(true);
  const act = useHuntAdminAction();
  const [pending, setPending] = useState<Pending | null>(null);
  const [filter, setFilter] = useState("");
  const roles = useAdminHuntRoles(pending?.kind === "role" ? pending.hunt.uid : null);
  const close = () => setPending(null);

  const run = (action: HuntAdminAction, done: string) =>
    act.mutate(action, {
      onSuccess: (data) => {
        close();
        notifications.show({ message: done, color: "green" });
        if (data.failed_count) {
          notifications.show({
            message: `${data.failed_count} channel or category could not be updated.${action.kind === "role" ? " Pick the same role again to finish the change." : ""}`,
            color: "yellow",
          });
        }
        if (data.posted === false) {
          notifications.show({
            message: "This wasn't posted to the server's bot channel. Check that one is set and the bot can post there.",
            color: "yellow",
          });
        }
      },
      onError: (e) => notifications.show({ message: roleErrorMessage(e), color: "red" }),
    });

  if (hunts.isLoading) return <Center h={120}><Loader size="sm" /></Center>;
  if (hunts.isError) return <Alert color="red">Could not load the hunts.</Alert>;

  const wanted = filter.trim().toLowerCase();
  const rows = (hunts.data?.hunts ?? []).filter(
    (h) => !wanted || `${h.name} ${h.server ?? ""}`.toLowerCase().includes(wanted),
  );
  const hunt = pending?.hunt;
  const archived = hunt?.archived ?? false;
  const teamArchive = pending?.kind === "archive" && !!hunt?.is_team_hunt && !archived;

  return (
    <Stack gap="md">
      <Title order={3}>Hunt admin</Title>
      <Text size="sm" c="dimmed">
        {isRoot
          ? "Every hunt on every server."
          : "Every hunt on the servers you are an admin on, and on the team servers of a hub you are an admin on."}{" "}
        Changes made here are posted to that server's bot channel, and
        don't add you to any team.
      </Text>
      <TextInput label="Find a hunt or server" value={filter} onChange={(e) => setFilter(e.currentTarget.value)} />
      <Table.ScrollContainer minWidth={640}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Hunt</Table.Th>
              <Table.Th>Server</Table.Th>
              <Table.Th>Team role</Table.Th>
              <Table.Th>Puzzles</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((h) => (
              <Table.Tr key={h.uid}>
                <Table.Td>
                  {h.name} {h.archived && <Badge size="xs" color="gray">Archived</Badge>}
                </Table.Td>
                <Table.Td>{h.server ?? "Bot not on it"}</Table.Td>
                <Table.Td>{h.role_name ?? (h.is_gated ? "Missing" : "None")}</Table.Td>
                <Table.Td>{h.puzzle_count}</Table.Td>
                <Table.Td>
                  <Group gap={4} justify="flex-end" wrap="nowrap">
                    <Button size="xs" variant="light" disabled={!h.server} onClick={() => h.archived
                      ? notifications.show({ message: "The hunt is archived. Unarchive it first.", color: "yellow" })
                      : setPending({ kind: "role", hunt: h })}>
                      Change role
                    </Button>
                    {/* One width for both words, so the columns of buttons line up. */}
                    <Button size="xs" variant="default" w={92} onClick={() => setPending({ kind: "archive", hunt: h })}>
                      {h.archived ? "Unarchive" : "Archive"}
                    </Button>
                    <Button size="xs" variant="light" color="red" onClick={() => setPending({ kind: "delete", hunt: h })}>
                      Delete
                    </Button>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {rows.length === 0 && (
        <Text size="sm" c="dimmed">{wanted ? "No hunt or server matches." : "There are no hunts you can administer."}</Text>
      )}

      <ChangeRoleModal
        opened={pending?.kind === "role"}
        onClose={close}
        huntName={hunt?.name}
        currentRole={hunt?.role_name ?? null}
        roles={roles.data?.roles}
        failed={roles.isError}
        loading={act.isPending}
        joinNote="You are not added to the new role."
        onConfirm={(role) =>
          hunt && run({ kind: "role", uid: hunt.uid, roleId: role.id }, `${hunt.name} is now gated to "${role.name}".`)
        }
      />
      <TypedConfirmModal
        opened={pending?.kind === "archive"}
        onClose={close}
        title={`${archived ? "Unarchive" : "Archive"} ${hunt?.name ?? ""}`}
        confirmPhrase={teamArchive ? (hunt?.name ?? "") : archived ? "unarchive" : "archive"}
        confirmLabel={teamArchive ? "Archive to hub" : archived ? "Unarchive" : "Archive"}
        loading={act.isPending}
        onConfirm={() => {
          if (!hunt) return;
          if (teamArchive) {
            run({ kind: "hubArchive", uid: hunt.uid, confirmName: hunt.name }, "Archiving to the hub has started.");
          } else {
            run({ kind: "archive", uid: hunt.uid, archived: !archived }, `${hunt.name} ${archived ? "unarchived" : "archived"}.`);
          }
        }}
      >
        <Text size="sm">
          {teamArchive
            ? "This team hunt is copied to its hub as threads and the team server is emptied. You need to be on that server and an admin on the hub."
            : archived
              ? "The hunt becomes active and editable again."
              : "This makes the hunt read-only for everyone."}
        </Text>
      </TypedConfirmModal>
      <TypedConfirmModal
        opened={pending?.kind === "delete"}
        onClose={close}
        title={`Delete ${hunt?.name ?? ""} permanently`}
        confirmPhrase={hunt?.name ?? ""}
        confirmLabel="Delete permanently"
        loading={act.isPending}
        onConfirm={() => hunt && run({ kind: "delete", uid: hunt.uid, confirmName: hunt.name }, `${hunt.name} deleted.`)}
      >
        <Text size="sm" c="red" fw={600}>
          This is irreversible: {hunt?.puzzle_count ?? 0} puzzle(s), all groups, Discord channels and
          categories, and the Google spreadsheets.
        </Text>
      </TypedConfirmModal>
    </Stack>
  );
}
