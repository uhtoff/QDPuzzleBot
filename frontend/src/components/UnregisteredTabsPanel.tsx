import { useState } from "react";
import { Anchor, Box, Button, Group, Paper, Select, Stack, Text } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useFindUnregisteredTabs, useRegisterTab, type UnregisteredTab } from "../api";
import type { Puzzle } from "../types";
import { notifyError } from "../util";

const HUNT = "hunt";

export const tabKey = (t: UnregisteredTab) => `${t.spreadsheet_id}/${t.page_id}`;

type NamedPuzzle = Pick<Puzzle, "id" | "name"> & { mini_puzzles?: { id: number; name: string }[] };

/** What a tab can be given to: the hunt, then every puzzle by name, a mini with its parent's. */
export function tabOwnerOptions(puzzles: NamedPuzzle[]): { value: string; label: string }[] {
  const seen = new Map<number, string>();
  for (const p of puzzles) {
    seen.set(p.id, p.name);
    for (const m of p.mini_puzzles ?? []) seen.set(m.id, `${m.name} (mini of ${p.name})`);
  }
  return [
    { value: HUNT, label: "The hunt" },
    ...[...seen].map(([id, label]) => ({ value: String(id), label }))
      .sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: "base", numeric: true })),
  ];
}

/** The puzzles the server filled in from the tabs' names, as the choosers' first values. */
export function suggestedOwners(tabs: UnregisteredTab[], options: { value: string }[]): Record<string, string> {
  const known = new Set(options.map((o) => o.value));
  return Object.fromEntries(tabs
    .filter((t) => t.puzzle_id != null && known.has(String(t.puzzle_id)))
    .map((t) => [tabKey(t), String(t.puzzle_id)]));
}

/** Manage → Maintenance: tabs people added by hand to a spreadsheet that several puzzles share,
 *  to be matched to the puzzle each belongs to. The dashboard's `!register_sheet`. */
export function UnregisteredTabsPanel({ uid, puzzles }: { uid: string; puzzles: NamedPuzzle[] }) {
  const find = useFindUnregisteredTabs(uid);
  const register = useRegisterTab(uid);
  const [tabs, setTabs] = useState<UnregisteredTab[] | null>(null);
  const [unread, setUnread] = useState<string[]>([]);
  const [owners, setOwners] = useState<Record<string, string>>({});
  // The rows still to do in the run under way; empty when none is.
  const [queue, setQueue] = useState<string[]>([]);
  const options = tabOwnerOptions(puzzles);
  const chosen = (tabs ?? []).filter((t) => owners[tabKey(t)]);
  const running = queue.length > 0;

  function findTabs() {
    find.mutate(undefined, {
      onSuccess: (r) => {
        setTabs(r.tabs);
        setUnread(r.unread);
        setOwners(suggestedOwners(r.tabs, options));
      },
      onError: notifyError,
    });
  }

  // One request per tab, in turn: each row goes as its tab is done, and one that
  // is refused stays, without stopping the rest.
  async function registerChosen() {
    const todo = chosen.map((tab) => ({ tab, owner: owners[tabKey(tab)] }));
    setQueue(todo.map(({ tab }) => tabKey(tab)));
    let done = 0;
    for (const { tab, owner } of todo) {
      const key = tabKey(tab);
      try {
        const r = await register.mutateAsync({ tab, puzzleId: owner === HUNT ? null : Number(owner) });
        done += 1;
        setTabs((now) => now?.filter((t) => tabKey(t) !== key) ?? null);
        if (r.original_left) {
          notifications.show({
            color: "yellow",
            message: `Couldn't delete the old copy of “${tab.title}” in ${tab.place}. Please delete it by hand.`,
          });
        }
      } catch (e) {
        notifyError(new Error(`${tab.title}: ${e instanceof Error ? e.message : String(e)}`));
      }
      setQueue((now) => now.filter((k) => k !== key));
    }
    if (done > 0) {
      notifications.show({ color: "green", message: `Registered ${done} tab${done === 1 ? "" : "s"}.` });
    }
  }

  return (
    <Stack gap={6}>
      <Text size="sm" fw={600}>Unregistered tabs</Text>
      <Text size="xs" c="dimmed">
        Finds tabs people added by hand to a spreadsheet that several puzzles share, so you can say
        which puzzle each belongs to. A registered tab gets the puzzle&rsquo;s name in brackets and
        is listed in its drawer. A tab in a different spreadsheet from its puzzle is moved there, so
        its link changes.
      </Text>
      <Group>
        <Button variant="light" size="xs" onClick={findTabs} loading={find.isPending} disabled={running}>
          Find tabs
        </Button>
      </Group>
      {unread.length > 0 && (
        <Text size="xs" c="orange">Couldn&rsquo;t read {unread.join(", ")}. Try again shortly.</Text>
      )}
      {tabs?.length === 0 && <Text size="sm" c="dimmed">No unregistered tabs.</Text>}
      {tabs?.map((t) => {
        const key = tabKey(t);
        return (
          <Paper key={key} withBorder p="xs" data-testid="unregistered-tab">
            <Group gap="xs" justify="space-between">
              <Box style={{ flex: "1 1 12rem", minWidth: 0 }}>
                {t.url ? (
                  <Anchor href={t.url} target="_blank" rel="noopener noreferrer" size="sm" lineClamp={1} title={t.title}>
                    {t.title}
                  </Anchor>
                ) : (
                  <Text size="sm" lineClamp={1} title={t.title}>{t.title}</Text>
                )}
                <Text size="xs" c="dimmed" lineClamp={1}>in {t.place}</Text>
              </Box>
              <Select
                size="xs"
                aria-label={`Puzzle for ${t.title}`}
                placeholder="Choose a puzzle"
                data={options}
                value={owners[key] ?? null}
                onChange={(v) => setOwners((now) => ({ ...now, [key]: v ?? "" }))}
                searchable
                clearable
                nothingFoundMessage="No puzzle of that name"
                disabled={running}
                style={{ flex: "1 1 12rem" }}
              />
            </Group>
          </Paper>
        );
      })}
      {tabs != null && tabs.length > 0 && (
        <Group>
          <Button size="xs" onClick={() => void registerChosen()} loading={running} disabled={chosen.length === 0}>
            {chosen.length === 0 ? "Register" : `Register ${chosen.length} tab${chosen.length === 1 ? "" : "s"}`}
          </Button>
        </Group>
      )}
    </Stack>
  );
}
