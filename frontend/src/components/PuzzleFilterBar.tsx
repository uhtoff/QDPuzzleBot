import type { ReactNode } from "react";
import { useMemo } from "react";
import { Button, Checkbox, Group, MultiSelect, Text, TextInput } from "@mantine/core";
import { IconFilterOff, IconSearch } from "@tabler/icons-react";
import type { Puzzle } from "../types";
import { formatPriority, formatStatus } from "../util";
import { EMPTY_FILTER, filterActive, uniqueValues, type PuzzleFilter } from "../lib/puzzleFilter";

interface Props {
  /** Every puzzle the view could show: the filter's options come from these. */
  puzzles: Puzzle[];
  filter: PuzzleFilter;
  onChange: (next: PuzzleFilter) => void;
  shown: number;
  total: number;
  /** Extra view-specific controls, placed before the count. */
  children?: ReactNode;
  /** A view-specific control for the far end of the row. */
  end?: ReactNode;
}

export function PuzzleFilterBar({ puzzles, filter, onChange, shown, total, children, end }: Props) {
  // Filter VALUES stay the stored strings (that is what the rows are matched
  // against); only the label is title-cased.
  const statusOptions = useMemo(
    () => uniqueValues(puzzles, "status").map((v) => ({ value: v, label: formatStatus(v) })),
    [puzzles],
  );
  const priorityOptions = useMemo(
    () => uniqueValues(puzzles, "priority").map((v) => ({ value: v, label: formatPriority(v) })),
    [puzzles],
  );
  const typeOptions = useMemo(() => uniqueValues(puzzles, "puzzle_type"), [puzzles]);
  const set = (patch: Partial<PuzzleFilter>) => onChange({ ...filter, ...patch });

  return (
    // One row on a laptop. The controls name themselves in their placeholders, so
    // no row of labels sits above them; each keeps its name for screen readers.
    <Group mb="xs" gap="sm" align="center" wrap="wrap">
      <TextInput
        aria-label="Search"
        placeholder="Name, solution, group…"
        leftSection={<IconSearch size={16} />}
        value={filter.search}
        onChange={(e) => set({ search: e.currentTarget.value })}
        w={215}
      />
      <MultiSelect
        aria-label="Status"
        placeholder={filter.statuses.length ? undefined : "Status"}
        data={statusOptions}
        value={filter.statuses}
        onChange={(statuses) => set({ statuses })}
        clearable
        w={165}
      />
      <MultiSelect
        aria-label="Priority"
        placeholder={filter.priorities.length ? undefined : "Priority"}
        data={priorityOptions}
        value={filter.priorities}
        onChange={(priorities) => set({ priorities })}
        clearable
        w={125}
      />
      <MultiSelect
        aria-label="Type"
        placeholder={filter.types.length ? undefined : "Type"}
        data={typeOptions}
        value={filter.types}
        onChange={(types) => set({ types })}
        clearable
        w={140}
      />
      <Checkbox
        label="Hide solved"
        checked={filter.hideSolved}
        onChange={(e) => set({ hideSolved: e.currentTarget.checked })}
      />
      {/* Offered only when there is something to reset. */}
      {filterActive(filter) && (
        <Button
          variant="subtle"
          size="compact-xs"
          leftSection={<IconFilterOff size={14} />}
          onClick={() => onChange(EMPTY_FILTER)}
        >
          Reset filters
        </Button>
      )}
      {children}
      <Text c="dimmed" size="sm">
        {shown} / {total}
      </Text>
      {end && <div style={{ marginLeft: "auto" }}>{end}</div>}
    </Group>
  );
}
