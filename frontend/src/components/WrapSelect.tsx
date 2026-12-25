// A select whose closed box shows the WHOLE chosen label, on as many lines as it
// needs. Mantine's Select keeps its value in a one-line input, which cuts a long
// label short ("In The Midway, The Big Top, The Ringm…"); here the box is a
// button, so the label wraps. For choices whose labels can be long, such as a
// file named after every group in it.
import type { ReactNode } from "react";
import { CheckIcon, Combobox, Group, InputBase, useCombobox } from "@mantine/core";

export function WrapSelect({
  label,
  description,
  data,
  value,
  onChange,
}: {
  label: ReactNode;
  description?: ReactNode;
  data: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
}) {
  const combobox = useCombobox({ onDropdownClose: () => combobox.resetSelectedOption() });
  const chosen = data.find((o) => o.value === value);
  return (
    <Combobox
      store={combobox}
      withinPortal
      onOptionSubmit={(next) => {
        onChange(next);
        combobox.closeDropdown();
      }}
    >
      <Combobox.Target>
        <InputBase
          component="button"
          type="button"
          pointer
          multiline
          label={label}
          description={description}
          rightSection={<Combobox.Chevron />}
          rightSectionPointerEvents="none"
          onClick={() => combobox.toggleDropdown()}
        >
          {chosen?.label}
        </InputBase>
      </Combobox.Target>
      <Combobox.Dropdown>
        <Combobox.Options>
          {data.map((o) => (
            <Combobox.Option key={o.value} value={o.value} active={o.value === value}>
              <Group gap="xs" wrap="nowrap" align="flex-start">
                {o.value === value && (
                  <CheckIcon size={12} style={{ flexShrink: 0, marginTop: 6, opacity: 0.4 }} />
                )}
                <span>{o.label}</span>
              </Group>
            </Combobox.Option>
          ))}
        </Combobox.Options>
      </Combobox.Dropdown>
    </Combobox>
  );
}
