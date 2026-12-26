import { memo } from "react";
import { ActionIcon, Group, Indicator } from "@mantine/core";
import { IconBrandDiscord, IconFileSpreadsheet, IconPuzzle } from "@tabler/icons-react";
import type { Puzzle } from "../types";
import { openPageViaExtension } from "../lib/extension";

interface Props {
  puzzle: Puzzle;
  onOpenChat: (puzzle: Puzzle) => void;
}

export const PuzzleLinks = memo(function PuzzleLinks({ puzzle, onOpenChat }: Props) {
  const sheetUrl = puzzle.sheet_url;
  const pageUrl = puzzle.url;
  // The sheet badge counts every sheet, the main one included, once there is more than one
  // (user, 2026-12-09: "1" over the icon read as one sheet when there were two).

  return (
    <Group gap={4} wrap="nowrap">
      {sheetUrl && (
        <Indicator label={puzzle.sheets.length + 1} size={16} disabled={puzzle.sheets.length === 0} color="var(--mantine-color-dimmed)" styles={{ indicator: { color: "var(--mantine-color-body)" } }} zIndex={1}>
          <ActionIcon
            component="a"
            href={sheetUrl}
            target="_blank"
            variant="subtle"
            color="gray"
            data-tip="Spreadsheet"
            aria-label="Spreadsheet"
          >
            <IconFileSpreadsheet size={16} />
          </ActionIcon>
        </Indicator>
      )}
      {puzzle.channel_id && (
        <ActionIcon
          variant="subtle"
          color="gray"
          onClick={() => onOpenChat(puzzle)}
          data-tip="Chat"
          aria-label="Chat"
        >
          <IconBrandDiscord size={16} />
        </ActionIcon>
      )}
      {pageUrl && (
        <ActionIcon
          component="a"
          href={pageUrl}
          target="_blank"
          variant="subtle"
          color="gray"
          data-tip="Puzzle page"
          aria-label="Puzzle page"
          onClick={(e) => openPageViaExtension(e, sheetUrl, pageUrl)}
        >
          <IconPuzzle size={16} />
        </ActionIcon>
      )}
    </Group>
  );
});
