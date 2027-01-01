import { useState } from "react";
import {
  Alert,
  Badge,
  Box,
  Button,
  Code,
  Divider,
  Group,
  Loader,
  Anchor,
  SegmentedControl,
  Stack,
  Text,
} from "@mantine/core";
import { IconAlertTriangle, IconCheck } from "@tabler/icons-react";
import { notifications } from "@mantine/notifications";
import { useReconcile, type ReconcilePart, type ReconcileResult } from "../api";
import { notifyError } from "../util";
import { TypedConfirmModal } from "./TypedConfirmModal";

const PARTS: { label: string; value: ReconcilePart }[] = [
  { label: "Both", value: "all" },
  { label: "Discord only", value: "discord" },
  { label: "Sheets only", value: "sheets" },
];

/** The line a one-sided run's results carry, so "no fixes needed" is not read
 *  as covering the half that was left out. Null for a run of both. */
export function reconcilePartNote(part: ReconcilePart | undefined): string | null {
  if (part === "discord") return "Discord only — Google Sheets were not checked.";
  if (part === "sheets") return "Sheets only — Discord channels were not checked.";
  return null;
}

// Kinds of action that change nothing: they ask someone to look
// (NEEDS_A_PERSON in bot/core/reconcile.py).
const NEEDS_A_PERSON = ["group_chat_unclear", "round_category_broken"];

/** What an apply says it did. */
export function reconcileAppliedMessage(actions: { kind: string }[]): string {
  const asking = actions.filter((a) => NEEDS_A_PERSON.includes(a.kind)).length;
  const applied = `Reconcile applied ${actions.length - asking} fix(es).`;
  if (!asking) return applied;
  return `${applied} ${asking} ${asking === 1 ? "item needs" : "items need"} a person: see the list.`;
}

/** What the orphan delete says it did, and what it left (as !reconcile does:
 *  _format_orphans_deleted in bot/cogs/puzzles.py). */
export function orphansDeletedMessage(
  result: Pick<
    ReconcileResult, "deleted" | "kept_channels" | "kept_tabs" | "in_use_unknown" | "failed"
  >,
): string {
  const channels = result.kept_channels ?? 0;
  const tabs = result.kept_tabs ?? 0;
  const kept = [
    channels && `${channels} channel${channels === 1 ? "" : "s"}`,
    tabs && `${tabs} tab${tabs === 1 ? "" : "s"}`,
  ].filter(Boolean).join(" and ");
  let text = `Deleted ${result.deleted} orphan(s).`;
  if (kept) text += ` ${kept} ${channels + tabs === 1 ? "was" : "were"} kept: in use now.`;
  if (result.failed) text += ` ${result.failed} could not be deleted.`;
  if (result.in_use_unknown) {
    text += " The bot couldn't check what is in use, so nothing more was deleted. " +
      "Run it again to finish.";
  }
  return text;
}

export function ReconcilePanel({ uid }: { uid: string }) {
  const reconcileMut = useReconcile(uid);
  const [report, setReport] = useState<ReconcileResult | null>(null);
  const [orphanConfirmOpen, setOrphanConfirmOpen] = useState(false);
  const [part, setPart] = useState<ReconcilePart>("all");
  const partNote = reconcilePartNote(report?.part);

  // A report belongs to the half it was run for: the orphan delete re-runs
  // with the half chosen now, so changing it clears what is shown.
  function choosePart(value: string) {
    setPart(value as ReconcilePart);
    setReport(null);
    setOrphanConfirmOpen(false);
  }

  async function runReport() {
    reconcileMut.mutate({ mode: "report", part }, {
      onSuccess: (data) => setReport(data),
      onError: notifyError,
    });
  }

  async function runApply() {
    reconcileMut.mutate({ mode: "apply", part }, {
      onSuccess: (data) => {
        setReport(data);
        notifications.show({
          message: reconcileAppliedMessage(data.actions),
          color: "green",
        });
      },
      onError: notifyError,
    });
  }

  function runDeleteOrphans() {
    if (!report) return;
    const confirmed = [
      ...report.orphan_channels.map((c) => c.name),
      ...report.orphan_tabs.map((t) => t.title),
    ];
    reconcileMut.mutate({ mode: "apply-orphans", part, confirmedOrphans: confirmed }, {
      onSuccess: (data) => {
        setReport(data);
        notifications.show({
          message: orphansDeletedMessage(data),
          color: data.in_use_unknown || data.failed ? "yellow" : "green",
        });
        setOrphanConfirmOpen(false);
      },
      onError: notifyError,
    });
  }

  const orphanNames = report
    ? [
        ...report.orphan_channels.map((c) => c.name),
        ...report.orphan_tabs.map((t) => t.title),
      ]
    : [];

  return (
    <Stack gap={6}>
      <Text size="sm" fw={600}>Reconcile Discord ↔ Database</Text>
      <Text size="xs" c="dimmed">
        Creates any missing Discord channels or Google Sheet tabs. &ldquo;Report&rdquo; is a dry
        run; deleting orphans needs a separate typed confirm. &ldquo;Discord only&rdquo; makes no
        Google Sheets call and &ldquo;Sheets only&rdquo; changes nothing in Discord.
      </Text>

      <SegmentedControl
        size="xs"
        aria-label="Which half to reconcile"
        value={part}
        onChange={choosePart}
        data={PARTS}
        disabled={reconcileMut.isPending}
        style={{ alignSelf: "flex-start" }}
      />

      <Group>
        <Button variant="light" size="xs" onClick={runReport} loading={reconcileMut.isPending}>
          Report (dry run)
        </Button>
        <Button variant="filled" color="blue" size="xs" onClick={runApply} loading={reconcileMut.isPending}>
          Apply fixes
        </Button>
      </Group>

      {report && (
        <Box>
          <Divider mb="sm" />

          {partNote && <Text size="xs" c="dimmed" mb="sm">{partNote}</Text>}

          {report.failures.length > 0 && (
            <Alert icon={<IconAlertTriangle size={16} />} color="red" mb="sm" title="Failures">
              {report.failures.map((f, i) => (
                <Text key={i} size="xs">
                  <b>{f.target}</b>: {f.error}
                </Text>
              ))}
            </Alert>
          )}

          {report.actions.length === 0 && orphanNames.length === 0 &&
            report.stray_files.length === 0 && report.failures.length === 0 ? (
            <Group gap={6}>
              <IconCheck size={16} color="green" />
              <Text size="sm" c="green">Everything looks good — no fixes needed.</Text>
            </Group>
          ) : (
            <>
              {report.actions.length > 0 && (
                <>
                  <Text size="sm" fw={600} mb={4}>
                    Actions ({report.actions.length})
                  </Text>
                  <Stack gap={2} mb="sm">
                    {report.actions.map((a, i) => (
                      <Group key={i} gap={6}>
                        <Badge size="xs" color="blue" variant="light">{a.kind}</Badge>
                        <Text size="xs">{a.target}</Text>
                        {a.detail && <Text size="xs" c="dimmed">— {a.detail}</Text>}
                      </Group>
                    ))}
                  </Stack>
                </>
              )}

              {report.stray_files.length > 0 && (
                <>
                  <Text size="sm" fw={600} mb={4} c="orange">
                    Stray files ({report.stray_files.length}) — in the hunt&rsquo;s Drive
                    folders but matching no puzzle; never deleted, tidy them by hand
                  </Text>
                  <Stack gap={2} mb="sm">
                    {report.stray_files.map((f) => (
                      <Group key={f.id} gap={6}>
                        <Badge size="xs" color="gray" variant="light">file</Badge>
                        {f.url ? (
                          <Anchor href={f.url} target="_blank" rel="noopener noreferrer" size="xs">
                            {f.name}
                          </Anchor>
                        ) : (
                          <Code>{f.name}</Code>
                        )}
                      </Group>
                    ))}
                  </Stack>
                </>
              )}

              {orphanNames.length > 0 && (
                <>
                  <Text size="sm" fw={600} mb={4} c="red">
                    Orphans ({orphanNames.length}) — not deleted yet
                  </Text>
                  <Stack gap={2} mb="sm">
                    {report.orphan_channels.map((c, i) => (
                      <Group key={`ch-${i}`} gap={6}>
                        <Badge size="xs" color="red" variant="light">channel</Badge>
                        <Code>{c.name}</Code>
                      </Group>
                    ))}
                    {report.orphan_tabs.map((t, i) => (
                      <Group key={`tab-${i}`} gap={6}>
                        <Badge size="xs" color="orange" variant="light">sheet tab</Badge>
                        <Code>{t.title}</Code>
                      </Group>
                    ))}
                  </Stack>
                  <Button
                    color="red"
                    variant="light"
                    size="xs"
                    onClick={() => setOrphanConfirmOpen(true)}
                    leftSection={<IconAlertTriangle size={14} />}
                  >
                    Delete {orphanNames.length} orphan{orphanNames.length === 1 ? "" : "s"}…
                  </Button>
                </>
              )}
            </>
          )}

          {report.deleted > 0 && (
            <Text size="sm" c="green" mt="xs">
              ✅ Deleted {report.deleted} orphan{report.deleted === 1 ? "" : "s"}.
            </Text>
          )}
        </Box>
      )}

      {reconcileMut.isPending && !report && (
        <Group gap={6}>
          <Loader size="xs" />
          <Text size="sm" c="dimmed">Running reconcile…</Text>
        </Group>
      )}

      <TypedConfirmModal
        opened={orphanConfirmOpen}
        onClose={() => setOrphanConfirmOpen(false)}
        onConfirm={runDeleteOrphans}
        title="Delete orphan channels and sheet tabs"
        confirmPhrase="delete orphans"
        confirmLabel="Delete orphans"
        loading={reconcileMut.isPending}
      >
        <Text size="sm" c="red">
          ⚠️ This permanently deletes {orphanNames.length} orphan Discord channel
          {report?.orphan_channels.length !== 1 ? "s" : ""} and/or sheet tab
          {report?.orphan_tabs.length !== 1 ? "s" : ""} that have no matching puzzle in the
          database. Type <b>delete orphans</b> to confirm.
        </Text>
      </TypedConfirmModal>
    </Stack>
  );
}
