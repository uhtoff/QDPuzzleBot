// The three-way sheet mode choice, as the create form, the team-server setup
// page and the Manage view all offer it (sheet engine stage 6).
import { Select } from "@mantine/core";
import { SHEET_MODE_OPTIONS, type SheetMode } from "../lib/sheetMode";

export function SheetModeSelect({
  value,
  onChange,
  disabled = false,
  label = "Spreadsheets",
}: {
  value: SheetMode;
  onChange: (mode: SheetMode) => void;
  disabled?: boolean;
  label?: string;
}) {
  const chosen = SHEET_MODE_OPTIONS.find((o) => o.value === value);
  return (
    <Select
      label={label}
      description={chosen?.description}
      data={SHEET_MODE_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
      value={value}
      onChange={(next) => {
        if (next) onChange(next as SheetMode);
      }}
      allowDeselect={false}
      disabled={disabled}
      comboboxProps={{ withinPortal: true }}
    />
  );
}
