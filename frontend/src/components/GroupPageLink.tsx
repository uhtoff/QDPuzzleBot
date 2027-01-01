import { useState } from "react";
import { ActionIcon, Button, Group, Popover, Stack, Text, TextInput } from "@mantine/core";
import { IconPencil, IconWorld, IconWorldPlus } from "@tabler/icons-react";
import { ApiError, useSetGroupLink } from "../api";
import { isRealGroup } from "../lib/placements";
import { safeHref } from "../lib/safeHref";
import type { BoardGroup } from "../types";

const MESSAGES: Record<string, string> = {
  bad_url: "That isn't a web address I can use. It should start with https://",
  url_changed: "Someone else has just changed this link. Close this and look again.",
  move_changed: "The groups' links have just changed. Save again.",
};

/** By-group board header: the group's own page on the hunt site, and the box that sets it.
 *  Two groups never share a page, so taking another group's is asked about first. */
export function GroupPageLink({ group, board, huntUid, editable }:
  { group: BoardGroup; board: BoardGroup[]; huntUid: string; editable: boolean }) {
  const [opened, setOpened] = useState(false);
  const [draft, setDraft] = useState("");
  const [shown, setShown] = useState("");            // the link when the box opened
  const [holders, setHolders] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const setLink = useSetGroupLink(huntUid);
  const href = safeHref(group.page_url);
  if (!isRealGroup(group) || (!href && !editable)) return null;

  function open() {
    setShown(group.page_url ?? "");
    setDraft(group.page_url ?? "");
    setHolders([]);
    setError(null);
    setOpened(true);
  }

  function save(url: string, clearIds?: number[]) {
    if (setLink.isPending) return;
    if (url === shown && !clearIds) return setOpened(false);
    setError(null);
    setHolders([]);
    setLink.mutate({ groupId: group.tag_group_id, url, expected: shown, clearIds }, {
      onSuccess: () => setOpened(false),
      onError: (e) => {
        const slug = e instanceof ApiError ? e.slug : undefined;
        if (e instanceof ApiError && slug === "page_taken") setHolders(e.detail.group_ids as number[]);
        else setError((slug && MESSAGES[slug]) || e.message);
      },
    });
  }

  const url = draft.trim();
  const holderNames = board.filter((g) => holders.includes(g.tag_group_id)).map((g) => g.name).join(", ");

  return (
    <Group gap={0} wrap="nowrap" mr="sm" style={{ flexShrink: 0 }}>
      {href && (
        <ActionIcon component="a" href={href} target="_blank" rel="noopener noreferrer" variant="subtle" color="gray"
          data-tip="Group page" aria-label="Group page">
          <IconWorld size={16} />
        </ActionIcon>
      )}
      {editable && (
        <Popover opened={opened} onChange={setOpened} position="bottom-end" withArrow shadow="md" trapFocus>
          <Popover.Target>
            <ActionIcon variant="subtle" color="gray" onClick={() => (opened ? setOpened(false) : open())}
              data-tip={href ? "Change group page…" : "Set group page…"}
              aria-label={href ? "Change group page" : "Set group page"}>
              {href ? <IconPencil size={16} /> : <IconWorldPlus size={16} />}
            </ActionIcon>
          </Popover.Target>
          <Popover.Dropdown w={360} maw="95vw">
            <Stack gap="xs">
              <TextInput
                size="xs"
                label={`${group.name}'s page on the hunt site`}
                placeholder="https://…"
                value={draft}
                error={error}
                onChange={(e) => { setDraft(e.currentTarget.value); setHolders([]); setError(null); }}
                onKeyDown={(e) => { if (e.key === "Enter" && url && !holders.length) save(url); }}
                data-autofocus
              />
              {holders.length > 0 && (
                <Text size="xs">That page is already linked to {holderNames}. Move it here?</Text>
              )}
              <Group gap="xs" justify="flex-end">
                {shown && (
                  <Button size="xs" variant="subtle" color="red" mr="auto" disabled={setLink.isPending} onClick={() => save("")}>
                    Remove link
                  </Button>
                )}
                {holders.length > 0
                  ? <Button size="xs" loading={setLink.isPending} onClick={() => save(url, holders)}>Move it here</Button>
                  : <Button size="xs" loading={setLink.isPending} disabled={!url} onClick={() => save(url)}>Save</Button>}
              </Group>
            </Stack>
          </Popover.Dropdown>
        </Popover>
      )}
    </Group>
  );
}
