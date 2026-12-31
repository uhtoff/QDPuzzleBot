import { ActionIcon, Anchor, Box, Button, CopyButton, Group, Popover, Stack, Text, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";
import {
  IconCheck,
  IconChevronDown,
  IconCopy,
  IconExternalLink,
  IconEye,
  IconEyeOff,
  IconPlus,
} from "@tabler/icons-react";
import type { HuntSheet } from "../types";
import { useAddHuntSheet, useTakeSheet } from "../api";
import { DeleteSheetModal, SheetActions } from "./SheetActions";
import { notifyError } from "../util";
import { formatRemaining, huntClock } from "../lib/huntClock";
import type { SheetMode } from "../lib/sheetMode";
import { shortDateTime, shortDayTime } from "../lib/when";

interface HuntInfoPanelProps {
  uid: string;
  url: string;
  start_timestamp: number | null;
  end_timestamp: number | null;
  sheet_url: string | null;
  solved_sheet_url: string | null;
  /** The Meta Matching tab; null until the bot has made it. */
  matching_sheet_url: string | null;
  sheet_mode: SheetMode;
  /** Files-mode hunts: the folder holding every puzzle's spreadsheet. */
  drive_folder_url: string | null;
  hunt_sheets: HuntSheet[];
  /** False for an archived hunt — read-only, exactly as the puzzle drawer is. */
  editable: boolean;
  /** Organiser tier: removing a hunt sheet deletes its Google tab, and the
   *  server refuses anyone below it, so the bin is not offered to them. */
  canManage: boolean;
  username: string;
  password: string;
  /** Phone width: the login folds behind a button beside the links, and the clock takes
   *  a line of its own with `solvedText` at its far end. */
  compact?: boolean;
  /** "10/21 solved", shown on the clock's line when compact (the page's progress bar
   *  is not drawn at that width). */
  solvedText?: string;
}

/** The time now, refreshed twice a minute so the countdown keeps up. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(id);
  }, []);
  return now;
}

function InfoLink({ href, label, tip }: { href: string; label: string; tip?: string }) {
  return (
    <Anchor href={href} target="_blank" size="sm" data-tip={tip} style={{ whiteSpace: "nowrap" }}>
      <IconExternalLink size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
      {label}
    </Anchor>
  );
}

function CopyIcon({ value, what }: { value: string; what: string }) {
  return (
    <CopyButton value={value} timeout={1500}>
      {({ copied, copy }) => (
        <ActionIcon
          variant="subtle"
          color={copied ? "green" : "gray"}
          size="sm"
          onClick={copy}
          data-tip={copied ? "Copied" : `Copy ${what}`}
          aria-label={`Copy ${what}`}
        >
          {copied ? <IconCheck size={14} /> : <IconCopy size={14} />}
        </ActionIcon>
      )}
    </CopyButton>
  );
}

interface HuntSheetsListProps {
  uid: string;
  hunt_sheets: HuntSheet[];
  editable: boolean;
  canManage: boolean;
  /** The bin was pressed: ask, outside this list (it sits in a popover, which a click in the
   *  dialog would close). */
  onDelete: (sheet: HuntSheet) => void;
}

/** The hunt's working sheets, with the box to add one: what the panel's
 *  "Hunt working sheets" button opens. */
export function HuntSheetsList({ uid, hunt_sheets, editable, canManage, onDelete }: HuntSheetsListProps) {
  const [sheetName, setSheetName] = useState("");
  const addHuntSheet = useAddHuntSheet(uid);
  const takeSheet = useTakeSheet(uid);

  function submitSheet() {
    // The name is optional — the service falls back to "Sheet for <hunt>",
    // mirroring !add_sheet with no argument.
    addHuntSheet.mutate(
      { name: sheetName.trim() },
      { onSuccess: () => setSheetName(""), onError: notifyError },
    );
  }

  return (
    <Stack gap={4}>
      {hunt_sheets.length === 0 && (
        <Text size="sm" c="dimmed">None yet.</Text>
      )}
      {hunt_sheets.map((s) => {
        const sheetUrl = s.url;
        return (
          <Group key={s.id} gap={6} wrap="nowrap">
            <IconExternalLink size={14} style={{ flexShrink: 0 }} />
            <Box style={{ flex: 1, minWidth: 0 }}>
              {sheetUrl ? (
                <Anchor href={sheetUrl} target="_blank" size="sm" lineClamp={1}
                        title={s.name}>
                  {s.name}
                </Anchor>
              ) : (
                <Text size="sm" lineClamp={1} title={s.name}>{s.name}</Text>
              )}
            </Box>
            {editable && canManage && (
              <SheetActions
                name={s.name}
                onUnlink={() => takeSheet.mutate({ puzzleId: null, sheetId: s.id, unlink: true })}
                onDelete={() => onDelete(s)}
              />
            )}
          </Group>
        );
      })}
      {editable && (
        <Group gap="xs" wrap="nowrap">
          <TextInput
            size="xs"
            placeholder="New hunt sheet name (optional)"
            value={sheetName}
            onChange={(e) => setSheetName(e.currentTarget.value)}
            onKeyDown={(e) => e.key === "Enter" && submitSheet()}
            style={{ flex: 1 }}
          />
          <Button
            size="xs"
            variant="light"
            leftSection={<IconPlus size={14} />}
            onClick={submitSheet}
            loading={addHuntSheet.isPending}
          >
            Add
          </Button>
        </Group>
      )}
    </Stack>
  );
}

export function HuntInfoPanel({
  uid,
  url,
  start_timestamp,
  end_timestamp,
  sheet_url,
  solved_sheet_url,
  matching_sheet_url,
  sheet_mode,
  drive_folder_url,
  hunt_sheets,
  editable,
  canManage,
  username,
  password,
  compact = false,
  solvedText,
}: HuntInfoPanelProps) {
  const [revealPassword, setRevealPassword] = useState(false);
  const [sheetsOpen, setSheetsOpen] = useState(false);
  const [deleteSheet, setDeleteSheet] = useState<HuntSheet | null>(null);
  const takeSheet = useTakeSheet(uid);
  const now = useNow();
  const clock = huntClock(start_timestamp, end_timestamp, now);
  const hasStart = start_timestamp != null && start_timestamp > 0;
  // Both times in full, for anyone who wants more than the next one.
  const clockTip = [
    hasStart ? `Start: ${shortDateTime(start_timestamp * 1000)}` : null,
    end_timestamp != null ? `End: ${shortDateTime(end_timestamp * 1000)}` : "No end date",
  ].filter(Boolean).join("\n");

  const nothingSet = !url && !hasStart && !sheet_url && !solved_sheet_url && !username && !password
    && hunt_sheets.length === 0;

  /* The hunt's own working sheets — somewhere to pick at something found in
          the hunt's alt text before anyone knows which puzzle it belongs to.
          Mirrors the puzzle drawer's Sheets section, and is the web equivalent
          of !add_sheet in the hunt's general channel. */
  const sheetsButton = (hunt_sheets.length > 0 || editable) && (
    // trapFocus: the list holds links and a text box, and Escape closes a
    // popover only while the focus is inside it.
    <Popover position="bottom-start" withArrow shadow="md" width={340} trapFocus opened={sheetsOpen} onChange={setSheetsOpen}>
      <Popover.Target>
        <Button
          variant="subtle"
          size="compact-sm"
          fw={400}
          // Its own padding would otherwise read as a wider gap than the links have.
          mx={-8}
          rightSection={<IconChevronDown size={14} />}
          onClick={() => setSheetsOpen((o) => !o)}
        >
          Hunt working sheets ({hunt_sheets.length})
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <HuntSheetsList uid={uid} hunt_sheets={hunt_sheets} editable={editable} canManage={canManage}
          onDelete={(s) => { setSheetsOpen(false); setDeleteSheet(s); }} />
      </Popover.Dropdown>
    </Popover>
  );

  const usernameField = username && (
    <Group gap={2} wrap="nowrap">
      <Text size="sm" ff="monospace">{username}</Text>
      <CopyIcon value={username} what="username" />
    </Group>
  );
  const passwordField = password && (
    <Group gap={2} wrap="nowrap">
      {revealPassword
        ? <Text size="sm" ff="monospace" style={{ wordBreak: "break-all" }}>{password}</Text>
        : <Text size="sm">••••••••</Text>}
      <ActionIcon
        variant="subtle"
        color="gray"
        size="sm"
        onClick={() => setRevealPassword((v) => !v)}
        data-tip={revealPassword ? "Hide password" : "Show password"}
        aria-label={revealPassword ? "Hide password" : "Show password"}
      >
        {revealPassword ? <IconEyeOff size={14} /> : <IconEye size={14} />}
      </ActionIcon>
      <CopyIcon value={password} what="password" />
    </Group>
  );
  // The hunt site's shared login. On a laptop it sits in the line; on a phone it opens
  // from a button, so it shares the links' row.
  const login = (username || password) && (compact ? (
    <Popover position="bottom-start" withArrow shadow="md" trapFocus>
      <Popover.Target>
        <Button variant="subtle" size="compact-sm" fw={400} mx={-8} rightSection={<IconChevronDown size={14} />}>
          Login
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap={6}>
          {username && (
            <Group gap="sm" wrap="nowrap" justify="space-between">
              <Text size="sm" c="dimmed">Username</Text>
              {usernameField}
            </Group>
          )}
          {password && (
            <Group gap="sm" wrap="nowrap" justify="space-between">
              <Text size="sm" c="dimmed">Password</Text>
              {passwordField}
            </Group>
          )}
        </Stack>
      </Popover.Dropdown>
    </Popover>
  ) : (
    <Group gap={6} wrap="nowrap">
      <Text size="sm" c="dimmed">Login</Text>
      {usernameField}
      {passwordField}
    </Group>
  ));

  const clockText = (
    <Text size="sm" data-tip={clockTip}>
      {clock.kind === "open" && "No end date"}
      {clock.kind === "ended" && `Ended ${shortDayTime(clock.at * 1000)}`}
      {(clock.kind === "starts" || clock.kind === "ends") && (
        <>
          {clock.kind === "starts" ? "Starts" : "Ends"} {shortDayTime(clock.at * 1000)}{" "}
          <Text span c="dimmed" inherit>(in {formatRemaining(clock.remainingMs)})</Text>
        </>
      )}
    </Text>
  );

  // One line under the hunt's name on a laptop. Everything here is read once or reached
  // for now and then, so it stays out of the board's way. A phone gets the links and the
  // login on one row, then the working sheets, then the clock with the solved count.
  return (
    <Group gap="lg" wrap="wrap" align="center" style={{ rowGap: 4 }}>
      {url && <InfoLink href={url} label="Hunt website" tip={url} />}
      {sheet_url && (sheet_mode === "tabs" ? (
        <InfoLink href={sheet_url} label="Google Sheet" />
      ) : (
        <InfoLink href={sheet_url} label="Reference sheet" tip="Formula help and useful links" />
      ))}
      {matching_sheet_url && (
        <InfoLink href={matching_sheet_url} label="Meta Matching" tip="Match answers to metas" />
      )}
      {solved_sheet_url && <InfoLink href={solved_sheet_url} label="Solved puzzles sheet" />}
      {drive_folder_url && (
        <InfoLink href={drive_folder_url} label="Drive folder" tip="Every puzzle's sheet" />
      )}
      {compact ? <>{login}{sheetsButton}</> : <>{sheetsButton}{login}</>}
      {compact ? (
        <Group justify="space-between" wrap="nowrap" gap="sm" style={{ flex: "1 1 100%" }}>
          {clockText}
          {solvedText && <Text size="sm" style={{ whiteSpace: "nowrap" }}>{solvedText}</Text>}
        </Group>
      ) : clockText}

      {nothingSet && <Text size="sm" c="dimmed">No hunt settings configured yet.</Text>}
      <DeleteSheetModal
        sheet={deleteSheet}
        onClose={() => setDeleteSheet(null)}
        onConfirm={(sheetId) => takeSheet.mutate({ puzzleId: null, sheetId, unlink: false })}
      />
    </Group>
  );
}
