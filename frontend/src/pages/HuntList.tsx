import {
  Accordion,
  Alert,
  Badge,
  Button,
  Card,
  Center,
  Checkbox,
  Switch,
  Collapse,
  Divider,
  Group,
  Loader,
  Modal,
  Progress,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { notifications } from "@mantine/notifications";
import { useQueryClient } from "@tanstack/react-query";
import { IconChevronDown, IconChevronUp, IconPlus, IconShieldOff } from "@tabler/icons-react";
import { useAdminGuilds, useCreateHunt, useHunts, type CreateHuntPayload } from "../api";
import { HEADER_STYLE_OPTIONS } from "../components/AdminSettingsPanel";
import { ConfirmModal } from "../components/ConfirmModal";
import { EndTimeInput, endTimeError } from "../components/EndTimeInput";
import { useViewAs } from "../context/ViewAsContext";
import { useActivityFeed } from "../hooks/useActivityFeed";
import type { HuntSummary } from "../types";
import { huntCardWhen } from "../lib/huntClock";
import "../components/PuzzleTable.css";
import { UTC_OFFSET_OPTIONS, browserOffsetMinutes, localToTs } from "../util";
import { SheetModeSelect } from "../components/SheetModeSelect";
import { canHaveSolvedSheet, DEFAULT_SHEET_MODE, type SheetMode } from "../lib/sheetMode";

// A card answers "which hunt, how far along, and when". The server's name is the heading
// of the section the card sits in, so it is not repeated here, and nor is "Archived" under
// "Old hunts". A running hunt is light blue and an old one plain with a grey name: the
// board's own colours for what still needs doing and what is done (PuzzleTable.css).
function HuntCard({ hunt }: { hunt: HuntSummary }) {
  const when = huntCardWhen(hunt, Date.now());
  const counted = hunt.total > 0;
  return (
    <Card
      component={Link}
      to={`/hunts/${hunt.uid}`}
      shadow="sm"
      padding="lg"
      radius="md"
      withBorder
      data-open={!hunt.archived || undefined}
      data-solved={hunt.archived || undefined}
    >
      <Group justify="space-between" wrap="nowrap" align="baseline">
        <Text className="puzzle-name" fw={600} truncate>
          {hunt.name}
        </Text>
        {counted && (
          <Text size="sm" style={{ whiteSpace: "nowrap" }}>
            {hunt.solved}/{hunt.total} solved
          </Text>
        )}
      </Group>
      {hunt.team_name && (
        <Text c="dimmed" size="sm" mt={2} truncate>
          {hunt.team_name}
        </Text>
      )}
      {counted && !hunt.archived && (
        <Progress value={(hunt.solved / hunt.total) * 100} color="green" size="sm" mt="sm" aria-label="Solved" />
      )}
      {when && (
        <Text c="dimmed" size="sm" mt="sm">
          {when}
        </Text>
      )}
    </Card>
  );
}

function sortByStartDesc(hunts: HuntSummary[]): HuntSummary[] {
  return [...hunts].sort((a, b) => {
    const at = a.start_time ? Date.parse(a.start_time) : -Infinity;
    const bt = b.start_time ? Date.parse(b.start_time) : -Infinity;
    return bt - at;
  });
}

interface GuildGroup {
  key: string;
  guildName: string | null;
  hunts: HuntSummary[];
}

function groupByGuild(hunts: HuntSummary[]): GuildGroup[] {
  const groups: GuildGroup[] = [];
  const byKey = new Map<string, GuildGroup>();
  for (const hunt of hunts) {
    const key = hunt.guild_snowflake != null ? String(hunt.guild_snowflake) : "unknown";
    let group = byKey.get(key);
    if (!group) {
      group = { key, guildName: hunt.guild_name, hunts: [] };
      byKey.set(key, group);
      groups.push(group);
    }
    group.hunts.push(hunt);
  }
  return groups;
}

function HuntSection({ hunts, defaultOpen }: { hunts: HuntSummary[]; defaultOpen: boolean }) {
  const groups = groupByGuild(sortByStartDesc(hunts));
  return (
    <Accordion multiple variant="separated" defaultValue={defaultOpen ? groups.map((g) => g.key) : []}>
      {groups.map((g) => (
        <Accordion.Item key={g.key} value={g.key}>
          <Accordion.Control>
            <Group gap="xs">
              <Text fw={600}>{g.guildName ?? "Unknown server"}</Text>
              <Badge variant="light" color="gray">
                {g.hunts.length}
              </Badge>
            </Group>
          </Accordion.Control>
          <Accordion.Panel>
            <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
              {g.hunts.map((h) => (
                <HuntCard key={h.uid} hunt={h} />
              ))}
            </SimpleGrid>
          </Accordion.Panel>
        </Accordion.Item>
      ))}
    </Accordion>
  );
}

function NewHuntModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const { data: guilds } = useAdminGuilds();
  const createMut = useCreateHunt();

  const [guildId, setGuildId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [startLocal, setStartLocal] = useState("");
  const [startOffsetMinutes, setStartOffsetMinutes] = useState(browserOffsetMinutes);
  const [noEnd, setNoEnd] = useState(true);
  const [endLocal, setEndLocal] = useState("");
  const [endOffsetMinutes, setEndOffsetMinutes] = useState(browserOffsetMinutes);
  const [roleName, setRoleName] = useState("");
  const [teamName, setTeamName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [createSolvedSheet, setCreateSolvedSheet] = useState(false);
  const [sheetMode, setSheetMode] = useState<SheetMode>(DEFAULT_SHEET_MODE);
  const [voicePerPuzzle, setVoicePerPuzzle] = useState(false);
  // A groups hunt only: ungrouped puzzles share the Reference spreadsheet (the default).
  const [sharedUnassigned, setSharedUnassigned] = useState(true);
  const [headerStyle, setHeaderStyle] = useState<"full" | "compact">("compact");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [confirmRole, setConfirmRole] = useState<{ message: string; payload: CreateHuntPayload } | null>(null);

  const guildOptions = (guilds ?? []).map((g) => ({
    value: String(g.id),
    label: g.guild_name,
  }));

  // Picking a server resets the voice checkbox to that server's default, the
  // one !hunt and setup use; the admin can still change it before creating.
  const chooseGuild = (id: string | null) => {
    setGuildId(id);
    const g = (guilds ?? []).find((x) => String(x.id) === id);
    setVoicePerPuzzle(g?.voice_per_puzzle_default ?? false);
    // Suggested from this server's last hunt; the admin confirms or corrects it.
    setTeamName(g?.team_name_suggestion ?? "");
  };

  const submit = (payload: CreateHuntPayload) => {
    createMut.mutate(payload, {
      onSuccess: (data) => {
        // The named role already exists — ask the admin to confirm reuse, then
        // resubmit the same payload with confirm_existing_role: true.
        if (data.needs_confirm === "existing_role") {
          setConfirmRole({
            message: data.message ?? "That role already exists — reuse it for this hunt?",
            payload,
          });
          return;
        }
        notifications.show({ message: `Hunt "${name}" created.`, color: "green" });
        if (data.warning === "role_not_applied") {
          notifications.show({
            message: "Hunt created, but it couldn't be gated to that role — it's open (ungated).",
            color: "yellow",
          });
        }
        // Stays until dismissed: gated servers are rare, so this is easy to forget.
        if (data.organiser_reminder) {
          notifications.show({
            title: "Organiser role on this server",
            message: data.organiser_reminder,
            color: "yellow",
            autoClose: false,
          });
        }
        onClose();
        if (data.uid) navigate(`/hunts/${data.uid}`);
      },
      onError: (e) => {
        notifications.show({ message: (e as Error).message, color: "red" });
      },
    });
  };

  const startTs = startLocal ? localToTs(startLocal, startOffsetMinutes) : null;
  const endTs = !noEnd && endLocal ? localToTs(endLocal, endOffsetMinutes) : null;
  const endError = endTimeError(noEnd, endTs, startTs);

  const handleSubmit = () => {
    if (!guildId || !name.trim() || !url.trim() || !startLocal || endError) return;
    const startTimestamp = startTs;
    if (startTimestamp == null) return;

    const payload: CreateHuntPayload = {
      guild_id: Number(guildId),
      name: name.trim(),
      url: url.trim(),
      start_timestamp: startTimestamp,
    };
    if (endTs != null) payload.end_timestamp = endTs;
    if (roleName.trim()) payload.role_name = roleName.trim();
    if (teamName.trim()) payload.team_name = teamName.trim();
    if (username.trim()) payload.username = username.trim();
    if (password.trim()) payload.password = password.trim();
    // Sent either way: the server has its own default, so any other mode must say so.
    // Only a tabs hunt has a solved spreadsheet, so the two are never sent together otherwise.
    payload.sheet_mode = sheetMode;
    if (canHaveSolvedSheet(sheetMode) && createSolvedSheet) payload.create_solved_sheet = true;
    payload.voice_per_puzzle = voicePerPuzzle;
    if (sheetMode === "groups" && !sharedUnassigned) payload.shared_unassigned_sheet = false;
    payload.header_style = headerStyle;

    submit(payload);
  };

  const canSubmit = !!guildId && !!name.trim() && !!url.trim() && !!startLocal && !endError;

  return (
    <>
    <Modal opened={opened} onClose={onClose} title="New hunt" size="md">
      <Stack gap="sm">
        <Select
          label="Discord server"
          placeholder="Select server"
          data={guildOptions}
          value={guildId}
          onChange={chooseGuild}
          required
        />
        <TextInput
          label="Hunt name"
          placeholder="My Hunt 2025"
          value={name}
          onChange={(e) => setName(e.currentTarget.value)}
          required
        />
        <TextInput
          label="Website URL"
          placeholder="https://hunt.example.com/"
          value={url}
          onChange={(e) => setUrl(e.currentTarget.value)}
          required
        />
        <Group align="flex-end" gap="sm" wrap="nowrap">
          <TextInput
            type="datetime-local"
            label="Start time"
            value={startLocal}
            onChange={(e) => setStartLocal(e.currentTarget.value)}
            required
            style={{ flex: 1 }}
          />
          <Select
            label="Timezone"
            data={UTC_OFFSET_OPTIONS}
            value={String(startOffsetMinutes)}
            onChange={(val) => val != null && setStartOffsetMinutes(Number(val))}
            allowDeselect={false}
            w={140}
          />
        </Group>
        <EndTimeInput
          noEnd={noEnd}
          onNoEndChange={(v) => {
            // Opening the end date starts it in the start's timezone.
            if (!v && !endLocal) setEndOffsetMinutes(startOffsetMinutes);
            setNoEnd(v);
          }}
          local={endLocal}
          onLocalChange={setEndLocal}
          offsetMinutes={endOffsetMinutes}
          onOffsetChange={setEndOffsetMinutes}
          error={endLocal ? endError : null}
        />
        <TextInput
          label="Team name"
          description="The team playing this hunt, as shown on the dashboard."
          maxLength={150}
          value={teamName}
          onChange={(e) => setTeamName(e.currentTarget.value)}
        />

        <Divider />

        <Group onClick={() => setAdvancedOpen((o) => !o)} style={{ cursor: "pointer" }}>
          {advancedOpen ? <IconChevronUp size={16} /> : <IconChevronDown size={16} />}
          <Text size="sm" fw={600}>Advanced</Text>
        </Group>
        <Collapse in={advancedOpen}>
          <Stack gap="sm" pb="sm">
            <TextInput
              label="Team role name"
              description="Discord role to assign to hunt members."
              placeholder="Hunt Team"
              value={roleName}
              onChange={(e) => setRoleName(e.currentTarget.value)}
            />
            <TextInput
              label="Shared username"
              value={username}
              onChange={(e) => setUsername(e.currentTarget.value)}
            />
            <TextInput
              autoComplete="off"
              label="Shared password"
              value={password}
              onChange={(e) => setPassword(e.currentTarget.value)}
            />
            <SheetModeSelect value={sheetMode} onChange={setSheetMode} />
            {sheetMode === "groups" && (
              <Switch
                label="Puzzles with no group share the Reference spreadsheet"
                description="Off: each gets a spreadsheet of its own. Either way its sheet moves into a group's file the first time it is moved onto one. Can be changed later in Manage."
                checked={sharedUnassigned}
                onChange={(e) => setSharedUnassigned(e.currentTarget.checked)}
              />
            )}
          </Stack>
        </Collapse>

        {canHaveSolvedSheet(sheetMode) && (
          <Checkbox
            label="Move solved feeders to their own sheet"
            checked={createSolvedSheet}
            onChange={(e) => setCreateSolvedSheet(e.currentTarget.checked)}
          />
        )}

        <Checkbox
          label="Voice channel for every puzzle"
          description="Each new puzzle gets its own voice channel. Can be changed later in the hunt's Manage view."
          checked={voicePerPuzzle}
          onChange={(e) => setVoicePerPuzzle(e.currentTarget.checked)}
        />

        <Select
          label="Header style"
          description="Compact: title, status and feeds in three cells. Full: the original labelled header."
          data={[...HEADER_STYLE_OPTIONS]}
          value={headerStyle}
          allowDeselect={false}
          onChange={(val) => {
            if (val === "full" || val === "compact") setHeaderStyle(val);
          }}
        />

        <Button onClick={handleSubmit} loading={createMut.isPending} disabled={!canSubmit}>
          Create hunt
        </Button>
      </Stack>
    </Modal>
    <ConfirmModal
      opened={confirmRole !== null}
      onClose={() => setConfirmRole(null)}
      onConfirm={() => {
        if (confirmRole) submit({ ...confirmRole.payload, confirm_existing_role: true });
        setConfirmRole(null);
      }}
      title="Role already exists"
      message={confirmRole?.message ?? ""}
      confirmLabel="Reuse role"
      confirmColor="orange"
    />
    </>
  );
}

export default function HuntList() {
  const { data, isLoading, error } = useHunts();
  const { data: adminGuilds } = useAdminGuilds();
  const { viewAs } = useViewAs();
  const navigate = useNavigate();
  const [newHuntOpen, setNewHuntOpen] = useState(false);
  const qc = useQueryClient();
  // A "board" event's uid isn't necessarily already in our list (that's the
  // point for a brand-new hunt, e.g. from a bang !hunt), so unlike HuntBoard's
  // per-hunt filter, any board push just re-fetches the whole list.
  useActivityFeed(() => qc.invalidateQueries({ queryKey: ["hunts"] }));

  // Respect the Admin "view as" ceiling: hide the New hunt button when previewing
  // as a non-admin.
  const isAdmin = (adminGuilds ?? []).length > 0 && viewAs === "admin";
  // Only the ADMIN tier earns a banner: an unpinned organiser tier is a
  // legitimate steady state, and nagging about it would train people to ignore
  // this. Hidden while previewing as a non-admin, like the New hunt button.
  const unpinnedGuilds = isAdmin
    ? (adminGuilds ?? []).filter((g) => !g.admin_tier_pinned)
    : [];

  if (isLoading) {
    return (
      <Center h={200}>
        <Loader />
      </Center>
    );
  }
  if (error || !data) {
    return <Text c="red">Failed to load hunts.</Text>;
  }

  return (
    <Stack gap="xl">
      {unpinnedGuilds.map((g) => (
        <Alert
          key={g.id}
          color="orange"
          icon={<IconShieldOff size={16} />}
          title={`${g.guild_name}: admin roles are not pinned`}
        >
          <Stack gap="xs" align="flex-start">
            <Text size="sm">
              This server still decides who is an admin by role <b>name</b> (Moderator,
              mod, admin). Anyone there with Discord&apos;s <b>Manage Roles</b> permission
              can create a role with one of those names, assign it to themselves, and hold
              full admin — including deleting a hunt.
            </Text>
            <Button
              size="xs"
              variant="light"
              color="orange"
              onClick={() => navigate(`/guilds/${g.id}/settings`)}
            >
              Pin the admin roles
            </Button>
          </Stack>
        </Alert>
      ))}

      <Group justify="space-between">
        <Title order={3}>Active hunts</Title>
        {isAdmin && (
          <Button
            leftSection={<IconPlus size={16} />}
            size="sm"
            onClick={() => setNewHuntOpen(true)}
          >
            New hunt
          </Button>
        )}
      </Group>

      {data.active.length === 0 ? (
        <Text c="dimmed">No active hunts for your team right now.</Text>
      ) : (
        <HuntSection hunts={data.active} defaultOpen />
      )}

      {data.archived.length > 0 && (
        <Stack gap="xs">
          <Title order={3}>Old hunts</Title>
          <HuntSection hunts={data.archived} defaultOpen={false} />
        </Stack>
      )}

      <NewHuntModal opened={newHuntOpen} onClose={() => setNewHuntOpen(false)} />
    </Stack>
  );
}
