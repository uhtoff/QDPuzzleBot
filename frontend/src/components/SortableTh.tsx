// A puzzle-table heading that sorts by its column: click for ascending, again
// for descending, a third time for the usual order (see nextSort).
import { Group, Table, UnstyledButton, type TableThProps } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconSelector } from "@tabler/icons-react";
import { nextSort, type PuzzleSort, type SortColumn } from "../lib/puzzleSort";

interface Props extends Omit<TableThProps, "children"> {
  column: SortColumn;
  label: string;
  sort: PuzzleSort;
  onSort: (next: PuzzleSort) => void;
}

export function SortableTh({ column, label, sort, onSort, ...thProps }: Props) {
  const dir = sort?.column === column ? sort.dir : null;
  const Icon = dir === "asc" ? IconArrowUp : dir === "desc" ? IconArrowDown : IconSelector;
  return (
    <Table.Th {...thProps} aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"}>
      <UnstyledButton
        onClick={() => onSort(nextSort(sort, column))}
        style={{ font: "inherit", fontWeight: "inherit" }}
        data-tip={dir === "desc" ? "Back to the usual order" : dir === "asc" ? `Sort by ${label}, reversed` : `Sort by ${label}`}
      >
        <Group gap={4} wrap="nowrap" justify={thProps.ta === "right" ? "flex-end" : undefined}>
          {label}
          <Icon size={14} style={{ opacity: dir ? 1 : 0.35 }} />
        </Group>
      </UnstyledButton>
    </Table.Th>
  );
}
