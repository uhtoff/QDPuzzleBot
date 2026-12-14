import { useEffect, useRef } from "react";
import { Anchor, Stack, Text, TextInput, Textarea, type MantineSize } from "@mantine/core";
import { nameKeyAction } from "../lib/nameList";

/**
 * A name box that can turn into a several-names box, one per line (the
 * dashboard twin of `!p A, B, C`). One name stays a single line with Enter to
 * create, as before; "Add several at once", Shift+Enter, or pasting text with
 * line breaks swaps in a multi-line box. Ctrl/Cmd+Enter creates from either.
 */
export function NameListField({
  label, description, placeholder, size, value, onChange, several, onSeveralChange, onSubmit,
  autoFocus = false, notes = [],
}: {
  label?: string;
  description?: string;
  placeholder?: string;
  size?: MantineSize;
  value: string;
  onChange: (value: string) => void;
  several: boolean;
  onSeveralChange: (several: boolean) => void;
  /** Enter in the single box; Ctrl/Cmd+Enter in either. */
  onSubmit: () => void;
  autoFocus?: boolean;
  /** Lines about the typed list (skipped names, repeats, too many). */
  notes?: string[];
}) {
  // After the box is swapped from the keyboard or by a paste, typing carries
  // on in the new box, at the end of what is there.
  const severalBox = useRef<HTMLTextAreaElement>(null);
  const moveFocus = useRef(false);
  useEffect(() => {
    if (!several || !moveFocus.current) return;
    moveFocus.current = false;
    const box = severalBox.current;
    if (!box) return;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  }, [several]);

  function setSeveral(next: boolean) {
    // Back to one name: keep the first line, not a box with line breaks in it.
    if (!next) onChange(value.split(/\r?\n/).find((l) => l.trim()) ?? "");
    onSeveralChange(next);
  }
  return (
    <Stack gap={4} style={{ flex: 1 }}>
      {several ? (
        <Textarea
          label={label}
          description="One name per line."
          placeholder={placeholder}
          size={size}
          autosize
          minRows={3}
          maxRows={12}
          value={value}
          onChange={(e) => onChange(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (nameKeyAction(e, true) === "submit") { e.preventDefault(); onSubmit(); }
          }}
          ref={severalBox}
          autoFocus={autoFocus}
          data-autofocus
        />
      ) : (
        <TextInput
          label={label}
          description={description}
          placeholder={placeholder}
          size={size}
          value={value}
          onChange={(e) => onChange(e.currentTarget.value)}
          onKeyDown={(e) => {
            const action = nameKeyAction(e, false);
            if (action === null) return;
            e.preventDefault();
            if (action === "submit") return onSubmit();
            // Shift+Enter: this name becomes the first line of a list.
            moveFocus.current = true;
            onChange(value.trim() ? `${value}\n` : "");
            onSeveralChange(true);
          }}
          onPaste={(e) => {
            // A pasted list becomes a list, not one long name.
            const text = e.clipboardData.getData("text");
            if (!/\r?\n/.test(text.trim())) return;
            e.preventDefault();
            moveFocus.current = true;
            onChange(value ? `${value}\n${text}` : text);
            onSeveralChange(true);
          }}
          autoFocus={autoFocus}
          data-autofocus
        />
      )}
      {several && notes.map((note) => (
        <Text key={note} size="xs" c="dimmed">{note}</Text>
      ))}
      <Anchor component="button" type="button" size="xs" ta="left" onClick={() => setSeveral(!several)}>
        {several ? "Just one" : "Add several at once (Shift+Enter)"}
      </Anchor>
    </Stack>
  );
}
