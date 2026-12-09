import { useDraggable } from "@dnd-kit/core";
import { Box, Menu, Text } from "@mantine/core";
import { useState } from "react";
import type { Puzzle, PuzzleAnswer } from "../types";

/** A group an answer can be placed in, keyed by tag_group_id on the board. */
export interface ChipGroup {
  name: string;
  code: string | null;
}

/** Everything a chip's menu can ask the board to do; supplied by DragBoard. */
export interface AnswerOps {
  groupsById: Map<number, ChipGroup>;
  onOpenPicker: (puzzleId: number, answerId: number, mode: "add" | "move") => void;
  onRemoveFrom: (puzzleId: number, answerId: number, groupCode: string) => void;
  onFeedsNothing: (puzzleId: number, on: boolean, answerId: number | null) => void;
}

/** One answer of a multi-answer puzzle, shown on its card. Click for the
 *  placement menu; drag onto a group to move it there (onto Unassigned to clear). */
export function AnswerChip({
  puzzle,
  answer,
  columnId,
  ops,
}: {
  puzzle: Puzzle;
  answer: PuzzleAnswer;
  /** Disambiguates the dnd id when the puzzle sits in several columns. */
  columnId: number;
  ops: AnswerOps;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: `answer:${puzzle.id}:${answer.id}:${columnId}`,
    data: { kind: "answer", puzzleId: puzzle.id, answerId: answer.id, columnId },
  });
  const placed = answer.placements
    .map((id) => ({ id, group: ops.groupsById.get(id) }))
    .filter((x): x is { id: number; group: ChipGroup } => x.group != null);
  const others = placed.filter((x) => x.id !== columnId);

  return (
    <Menu opened={menuOpen} onChange={setMenuOpen} position="bottom-start" withinPortal shadow="md" width={220}>
      <Menu.Target>
        <Box
          ref={setNodeRef}
          {...attributes}
          {...listeners}
          // Keep the card's own drag from starting as well.
          onPointerDown={(e) => {
            listeners?.onPointerDown?.(e);
            e.stopPropagation();
          }}
          px={6}
          py={2}
          style={{
            transform: transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
            opacity: isDragging ? 0.4 : 1,
            cursor: "grab",
            border: `1px solid var(--mantine-color-green-light-color)`,
            borderRadius: "var(--mantine-radius-sm)",
            minWidth: 0,
          }}
        >
          <Text size="xs" ff="monospace" c="green" lineClamp={1}>
            {answer.answer}
          </Text>
          {/* The column already says where the chip is; name only the OTHER
              metas an answer also feeds (user, 2026-11-29). */}
          {others.length > 0 && (
            <Text size="10px" c="dimmed" lineClamp={1}>
              {/* "on", not "also", when it isn't placed here (a meta's own card shows every answer) */}
              {answer.placements.includes(columnId) ? "also" : "on"} {others.map((x) => x.group.name).join(", ")}
            </Text>
          )}
        </Box>
      </Menu.Target>
      <Menu.Dropdown onPointerDown={(e) => e.stopPropagation()}>
        <Menu.Item
          onClick={() => {
            setMenuOpen(false);
            ops.onOpenPicker(puzzle.id, answer.id, "move");
          }}
        >
          Move to…
        </Menu.Item>
        <Menu.Item
          onClick={() => {
            setMenuOpen(false);
            ops.onOpenPicker(puzzle.id, answer.id, "add");
          }}
        >
          Also feeds…
        </Menu.Item>
        {placed.map(
          ({ id, group }) =>
            group.code != null && (
              <Menu.Item
                key={id}
                color="red"
                onClick={() => {
                  setMenuOpen(false);
                  ops.onRemoveFrom(puzzle.id, answer.id, group.code!);
                }}
              >
                Remove from {group.name}
              </Menu.Item>
            ),
        )}
        {!puzzle.is_meta && (
          <>
            <Menu.Divider />
            <Menu.Item
              onClick={() => {
                setMenuOpen(false);
                ops.onFeedsNothing(puzzle.id, !answer.feeds_nothing, answer.id);
              }}
            >
              {answer.feeds_nothing ? "Feeds something" : "Feeds nothing"}
            </Menu.Item>
          </>
        )}
      </Menu.Dropdown>
    </Menu>
  );
}
