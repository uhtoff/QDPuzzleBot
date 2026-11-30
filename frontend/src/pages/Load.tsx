import { Alert, Anchor, Group, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { Link, useSearchParams } from "react-router-dom";
import { useRootLoad, useRootServers } from "../api";
import { LoadChart } from "../components/LoadChart";
import type { LoadServer } from "../lib/loadChart";

const RANGES = ["1h", "6h", "24h", "7d", "30d"];
const VIEWS = ["global", "guild", "hunt"];

function n(v: number | null): string {
  return v === null ? "–" : String(Math.round(v * 10) / 10);
}

export default function Load() {
  const [sp, setSp] = useSearchParams();
  const rawRange = sp.get("range") ?? "6h";
  const range = RANGES.includes(rawRange) ? rawRange : "6h";
  const rawView = sp.get("view") ?? "global";
  const id = sp.get("id");
  const view = VIEWS.includes(rawView) && (rawView === "global" || id) ? rawView : "global";

  const go = (next: { view?: string; id?: string | null; range?: string }) => {
    const q = new URLSearchParams();
    const v = next.view ?? view;
    const i = next.id === undefined ? id : next.id;
    q.set("view", v);
    if (v !== "global" && i) q.set("id", i);
    q.set("range", next.range ?? range);
    setSp(q);
  };

  const load = useRootLoad(view, view === "global" ? null : id, range);
  const servers = useRootServers(range);
  const list: LoadServer[] = servers.data?.servers ?? [];
  const guild =
    view === "guild"
      ? list.find((s) => s.guild_id === id)
      : view === "hunt"
        ? list.find((s) => s.hunts.some((h) => h.uid === id))
        : undefined;
  const huntName = guild?.hunts.find((h) => h.uid === id)?.name;
  const heading =
    view === "global"
      ? "Global"
      : view === "guild"
        ? `Server: ${guild?.name ?? id}`
        : `Hunt: ${huntName ?? id}`;
  const promDown = load.isError && load.error.message.startsWith("503");

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={3}>Load</Title>
        <SegmentedControl
          size="xs"
          value={range}
          onChange={(r) => go({ range: r })}
          data={RANGES}
        />
      </Group>

      <Group gap="xs">
        {view !== "global" && (
          <Anchor component="button" size="sm" onClick={() => go({ view: "global", id: null })}>
            ← Global
          </Anchor>
        )}
        {view === "hunt" && guild && (
          <Anchor component="button" size="sm" onClick={() => go({ view: "guild", id: guild.guild_id })}>
            ← {guild.name}
          </Anchor>
        )}
        <Text fw={600}>{heading}</Text>
      </Group>

      {view === "guild" && guild && guild.hunts.length > 0 && (
        <Group gap="xs">
          <Text size="sm" c="dimmed">
            Hunts:
          </Text>
          {guild.hunts.map((h) => (
            <Anchor
              key={h.uid}
              component={Link}
              size="sm"
              to={`/root/load?view=hunt&id=${encodeURIComponent(h.uid)}&range=${range}`}
            >
              {h.name}
            </Anchor>
          ))}
        </Group>
      )}

      {promDown ? (
        <Alert color="orange">Prometheus is not reachable</Alert>
      ) : load.isError ? (
        <Alert color="red">{load.error.message}</Alert>
      ) : load.isLoading ? (
        <Text c="dimmed">Loading…</Text>
      ) : (
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          {load.data?.panels.map((p) => <LoadChart key={p.key} panel={p} />)}
        </SimpleGrid>
      )}

      <Title order={5}>Servers</Title>
      {servers.isError ? (
        <Alert color="red">{servers.error.message}</Alert>
      ) : (
        <Table.ScrollContainer minWidth={640}>
          <Table highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Server</Table.Th>
                <Table.Th>Hunts</Table.Th>
                <Table.Th>Categories</Table.Th>
                <Table.Th>Channels</Table.Th>
                <Table.Th>Roles</Table.Th>
                <Table.Th>Peak Google/min</Table.Th>
                <Table.Th>Peak DB q/s</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {list.map((s) => (
                <Table.Tr key={s.guild_id}>
                  <Table.Td>
                    <Anchor component="button" size="sm" onClick={() => go({ view: "guild", id: s.guild_id })}>
                      {s.name}
                    </Anchor>
                  </Table.Td>
                  <Table.Td>
                    {s.hunts.length === 0
                      ? "–"
                      : s.hunts.map((h, i) => (
                          <span key={h.uid}>
                            {i > 0 && ", "}
                            <Anchor component={Link} size="sm" to={`/root/load?view=hunt&id=${encodeURIComponent(h.uid)}&range=${range}`}>
                              {h.name}
                            </Anchor>
                          </span>
                        ))}
                  </Table.Td>
                  <Table.Td>{s.categories}/50</Table.Td>
                  <Table.Td>{s.channels}/500</Table.Td>
                  <Table.Td>{s.roles}/250</Table.Td>
                  <Table.Td>{n(s.peak_google_per_min)}</Table.Td>
                  <Table.Td>{n(s.peak_db_qps)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  );
}
