// The puzzle lists' sort controls, placed in the filter bar. By group has no
// heading row to click, so it gets a "Sort by" picker (`picker`); both views
// get "Reset sort", beside "Reset filters" and styled like it.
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
            label="Sort by"
            placeholder="Usual order"
            data={SORT_COLUMNS}
            value={sort?.column ?? null}
            onChange={(v) => onChange(v ? { column: v as SortColumn, dir: sort?.dir ?? "asc" } : null)}
            clearable
            allowDeselect={false}
            w={150}
          />
          <ActionIcon
            variant="default"
            size="lg"
            mb={1}
            disabled={!sort}
            onClick={() => sort && onChange({ ...sort, dir: sort.dir === "asc" ? "desc" : "asc" })}
            data-tip={sort?.dir === "desc" ? "Descending: click for ascending" : "Ascending: click for descending"}
            aria-label={sort?.dir === "desc" ? "Sort ascending" : "Sort descending"}
          >
            {sort?.dir === "desc" ? <IconSortDescending size={18} /> : <IconSortAscending size={18} />}
          </ActionIcon>
        </>
      )}
      <Button
        variant="subtle"
        size="xs"
        mb={6}
        leftSection={<IconArrowsSort size={14} />}
        disabled={!sort}
        onClick={() => onChange(null)}
      >
        Reset sort
      </Button>
    </>
  );
}
