// The puzzle lists' sort controls, placed in the filter bar. By group has no
// heading row to click, so it gets a "Sort by" picker (`picker`). The direction
// button and "Reset sort" appear only while a sort is set.
import { ActionIcon, Button, Select } from "@mantine/core";
import { IconArrowsSort, IconSortAscending, IconSortDescending } from "@tabler/icons-react";
import { SORT_COLUMNS, type PuzzleSort, type SortColumn } from "../lib/puzzleSort";

interface Props {
  sort: PuzzleSort;
  onChange: (next: PuzzleSort) => void;
  picker?: boolean;
}

export function PuzzleSortControls({ sort, onChange, picker = false }: Props) {
  return (
    <>
      {picker && (
        <>
          <Select
            aria-label="Sort by"
            placeholder="Sort: usual order"
            data={SORT_COLUMNS}
            value={sort?.column ?? null}
            onChange={(v) => onChange(v ? { column: v as SortColumn, dir: sort?.dir ?? "asc" } : null)}
            clearable
            allowDeselect={false}
            w={165}
          />
          {sort && (
            <ActionIcon
              variant="default"
              size="lg"
              onClick={() => onChange({ ...sort, dir: sort.dir === "asc" ? "desc" : "asc" })}
              data-tip={sort.dir === "desc" ? "Descending: click for ascending" : "Ascending: click for descending"}
              aria-label={sort.dir === "desc" ? "Sort ascending" : "Sort descending"}
            >
              {sort.dir === "desc" ? <IconSortDescending size={18} /> : <IconSortAscending size={18} />}
            </ActionIcon>
          )}
        </>
      )}
      {sort && (
        <Button
          variant="subtle"
          size="compact-xs"
          leftSection={<IconArrowsSort size={14} />}
          onClick={() => onChange(null)}
        >
          Reset sort
        </Button>
      )}
    </>
  );
}
