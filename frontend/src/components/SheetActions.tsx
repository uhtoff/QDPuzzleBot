import { ActionIcon, Group } from "@mantine/core";
import { IconTrash, IconUnlink } from "@tabler/icons-react";
import { ConfirmModal } from "./ConfirmModal";

/** What an organiser can do to a listed sheet, the same two things whoever made its tab: take it
 *  off the list (the tab stays in Google Sheets), or delete the tab. */
export function SheetActions({ name, onUnlink, onDelete }: {
  name: string;
  onUnlink: () => void;
  onDelete: () => void;
}) {
  return (
    <Group gap={2} wrap="nowrap" style={{ flexShrink: 0 }}>
      <ActionIcon
        variant="subtle"
        color="gray"
        onClick={onUnlink}
        aria-label={`Unlink sheet ${name}`}
        title="Unlink: take it off this list. The tab stays in Google Sheets."
      >
        <IconUnlink size={14} />
      </ActionIcon>
      <ActionIcon
        variant="subtle"
        color="red"
        onClick={onDelete}
        aria-label={`Delete sheet ${name}`}
        title="Delete the tab from Google Sheets"
      >
        <IconTrash size={14} />
      </ActionIcon>
    </Group>
  );
}

/** Asks before a sheet's tab is deleted. `sheet` null: closed. */
export function DeleteSheetModal({ sheet, onClose, onConfirm }: {
  sheet: { id: number; name: string } | null;
  onClose: () => void;
  onConfirm: (sheetId: number) => void;
}) {
  return (
    <ConfirmModal
      opened={sheet !== null}
      onClose={onClose}
      onConfirm={() => {
        if (sheet) onConfirm(sheet.id);
        onClose();
      }}
      title="Delete sheet"
      message={`Delete "${sheet?.name ?? ""}" and everything in it from Google Sheets? To keep the tab and only take it off this list, use the unlink button instead.`}
      confirmLabel="Delete"
      confirmColor="red"
    />
  );
}
