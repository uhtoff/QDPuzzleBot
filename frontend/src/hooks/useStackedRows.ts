import { useMediaQuery } from "@mantine/hooks";

/**
 * Phone width: a board row stacks (the puzzle's name on its own line, its links
 * and buttons on the next) because beside them the name wrapped a few letters
 * at a time. Above this the compact and wide layouts fit a name on one line.
 */
export const STACKED_ROWS_QUERY = "(max-width: 600px)";

export function useStackedRows(): boolean {
  return useMediaQuery(STACKED_ROWS_QUERY) ?? false;
}
