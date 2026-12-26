import type { ReactNode } from "react";
import { useMemo } from "react";
import { Button, Checkbox, Collapse, Group, MultiSelect, Stack, Text, TextInput } from "@mantine/core";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import { IconAdjustmentsHorizontal, IconFilterOff, IconSearch } from "@tabler/icons-react";
import type { Puzzle } from "../types";
import { formatPriority, formatStatus } from "../util";
import { EMPTY_FILTER, filterActive, filterCount, uniqueValues, type PuzzleFilter } from "../lib/puzzleFilter";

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
  /** Whether the view is sorted: on a phone the sort controls are folded away with the
   *  filters, and the button that opens them counts a sort as one more thing in use. */
  sortActive?: boolean;
}

export function PuzzleFilterBar({ puzzles, filter, onChange, shown, total, children, end, sortActive = false }: Props) {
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

  // A phone has no room for the row: the search box stays, and the rest folds away
  // behind one button. (False until the browser has measured, so tests see the row.)
  const narrow = useMediaQuery("(max-width: 768px)") ?? false;
  const [open, { toggle }] = useDisclosure(false);
  // On a phone the pickers are two to a line (half the width, less half the gap between
  // them); on a laptop each has its own width.
  const sized = (w: number) => (narrow ? { w: "calc(50% - var(--mantine-spacing-sm) / 2)" } : { w });

  const search = (
    <TextInput
      aria-label="Search"
      placeholder="Name, solution, group…"
      leftSection={<IconSearch size={16} />}
      value={filter.search}
      onChange={(e) => set({ search: e.currentTarget.value })}
      {...(narrow ? { style: { flex: 1 } } : { w: 215 })}
    />
  );
  const controls = (
    <>
      <MultiSelect
        aria-label="Status"
        placeholder={filter.statuses.length ? undefined : "Status"}
        data={statusOptions}
        value={filter.statuses}
        onChange={(statuses) => set({ statuses })}
        clearable
        {...sized(165)}
      />
      <MultiSelect
        aria-label="Priority"
        placeholder={filter.priorities.length ? undefined : "Priority"}
        data={priorityOptions}
        value={filter.priorities}
        onChange={(priorities) => set({ priorities })}
        clearable
        {...sized(125)}
      />
      <MultiSelect
        aria-label="Type"
        placeholder={filter.types.length ? undefined : "Type"}
        data={typeOptions}
        value={filter.types}
        onChange={(types) => set({ types })}
        clearable
        {...sized(140)}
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
    </>
  );
  const count = (
    <Text c="dimmed" size="sm">
      {shown} / {total}
    </Text>
  );

  if (narrow) {
    const inUse = filterCount(filter) + (sortActive ? 1 : 0);
    return (
      <Stack gap="xs" mb="xs">
        <Group gap="sm" wrap="nowrap">
          {search}
          <Button
            variant="default"
            leftSection={<IconAdjustmentsHorizontal size={16} />}
            onClick={toggle}
            aria-expanded={open}
            style={{ flexShrink: 0 }}
          >
            Filter and sort{inUse > 0 ? ` (${inUse})` : ""}
          </Button>
        </Group>
        <Collapse in={open}>
          <Group gap="sm" align="center" wrap="wrap">{controls}</Group>
        </Collapse>
        <Group justify="space-between" align="center">
          {count}
          {end}
        </Group>
      </Stack>
    );
  }

  return (
    // One row on a laptop. The controls name themselves in their placeholders, so
    // no row of labels sits above them; each keeps its name for screen readers.
    <Group mb="xs" gap="sm" align="center" wrap="wrap">
      {search}
      {controls}
      {count}
      {end && <div style={{ marginLeft: "auto" }}>{end}</div>}
    </Group>
  );
}
