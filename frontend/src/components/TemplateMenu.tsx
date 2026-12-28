import { Button, Menu } from "@mantine/core";
import { IconTemplate } from "@tabler/icons-react";
import { useAddTemplate, useSheetTemplates, type SheetTemplate } from "../api";
import { trackInToast } from "../lib/progressToast";

/** Add a ready-made sheet for a type of puzzle to this one: the dashboard's `!add_template`.
 *  Nothing at all on a site that has no templates. */
export function TemplateMenu({ puzzleId, puzzleName, uid }: { puzzleId: number; puzzleName: string; uid: string }) {
  const { data: templates } = useSheetTemplates();
  const add = useAddTemplate(uid);
  if (!templates?.length) return null;

  // Google takes a second or more to copy one, so a toast follows it: the drawer may be closed by then.
  const pick = (t: SheetTemplate) => trackInToast({
    pending: `Adding ${t.name} to ${puzzleName}…`,
    run: () => add.mutateAsync({ puzzleId, template: t.id }),
    done: () => ({ message: `Added ${t.name} to ${puzzleName}.` }),
    failed: (message) => `Couldn't add ${t.name}: ${message}`,
  });

  return (
    <Menu position="bottom-start" withinPortal>
      <Menu.Target>
        <Button variant="light" leftSection={<IconTemplate size={14} />} loading={add.isPending}
          style={{ alignSelf: "flex-start" }}>
          Add a template
        </Button>
      </Menu.Target>
      {/* The height cuts a row in half, so a long list shows that it goes on. */}
      <Menu.Dropdown mah={300} style={{ overflowY: "auto" }}>
        {templates.map((t) => <Menu.Item key={t.id} onClick={() => pick(t)}>{t.name}</Menu.Item>)}
      </Menu.Dropdown>
    </Menu>
  );
}
