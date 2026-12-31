import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  ReconcilePanel, orphansDeletedMessage, reconcileAppliedMessage, reconcilePartNote,
} from "./ReconcilePanel";

function html() {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <ReconcilePanel uid="HUNT01" />
      </MantineProvider>
    </QueryClientProvider>,
  );
}

/** The radio input for one choice of the Discord / Sheets / Both selector. */
function input(out: string, value: string): string {
  const found = out.match(new RegExp(`<input[^>]*value="${value}"[^>]*>`));
  if (!found) throw new Error(`no input for ${value}`);
  return found[0];
}

describe("ReconcilePanel half selector", () => {
  it("offers Both, Discord only and Sheets only", () => {
    const out = html();
    expect(out).toContain("Both");
    expect(out).toContain("Discord only");
    expect(out).toContain("Sheets only");
  });

  it("starts on Both, so a run is what it always was", () => {
    const out = html();
    expect(input(out, "all")).toContain("checked");
    expect(input(out, "discord")).not.toContain("checked");
    expect(input(out, "sheets")).not.toContain("checked");
  });
});

describe("reconcilePartNote", () => {
  it("says which half a one-sided run left unchecked, and nothing for both", () => {
    expect(reconcilePartNote("all")).toBeNull();
    expect(reconcilePartNote(undefined)).toBeNull();
    expect(reconcilePartNote("discord")).toBe("Discord only — Google Sheets were not checked.");
    expect(reconcilePartNote("sheets")).toBe("Sheets only — Discord channels were not checked.");
  });
});

describe("reconcileAppliedMessage", () => {
  const of = (...kinds: string[]) => reconcileAppliedMessage(kinds.map((kind) => ({ kind })));

  it("counts only what was changed, and says what needs a person", () => {
    expect(of("channel_create", "group_chat_create")).toBe("Reconcile applied 2 fix(es).");
    expect(of("group_chat_unclear")).toBe(
      "Reconcile applied 0 fix(es). 1 item needs a person: see the list.");
    expect(of("channel_create", "group_chat_unclear", "round_category_broken")).toBe(
      "Reconcile applied 1 fix(es). 2 items need a person: see the list.");
  });
});

describe("orphansDeletedMessage", () => {
  it("says how many channels and tabs were kept because they are in use now", () => {
    expect(orphansDeletedMessage({ deleted: 2 })).toBe("Deleted 2 orphan(s).");
    expect(orphansDeletedMessage({ deleted: 2, kept_channels: 1, kept_tabs: 0, in_use_unknown: false })).toBe(
      "Deleted 2 orphan(s). 1 channel was kept: in use now.");
    expect(orphansDeletedMessage({ deleted: 0, kept_channels: 3 })).toBe(
      "Deleted 0 orphan(s). 3 channels were kept: in use now.");
    expect(orphansDeletedMessage({ deleted: 1, kept_channels: 0, kept_tabs: 1 })).toBe(
      "Deleted 1 orphan(s). 1 tab was kept: in use now.");
    expect(orphansDeletedMessage({ deleted: 0, kept_channels: 1, kept_tabs: 2 })).toBe(
      "Deleted 0 orphan(s). 1 channel and 2 tabs were kept: in use now.");
  });

  it("says when it stopped because it could not check", () => {
    expect(orphansDeletedMessage({ deleted: 0, kept_channels: 0, kept_tabs: 0, in_use_unknown: true })).toBe(
      "Deleted 0 orphan(s). The bot couldn't check what is in use, so nothing more was " +
      "deleted. Run it again to finish.");
  });

  it("says how many could not be deleted", () => {
    expect(orphansDeletedMessage({ deleted: 2, failed: 0 })).toBe("Deleted 2 orphan(s).");
    expect(orphansDeletedMessage({ deleted: 2, failed: 1 })).toBe(
      "Deleted 2 orphan(s). 1 could not be deleted.");
    expect(orphansDeletedMessage({ deleted: 0, kept_tabs: 1, failed: 2, in_use_unknown: true })).toBe(
      "Deleted 0 orphan(s). 1 tab was kept: in use now. 2 could not be deleted. " +
      "The bot couldn't check what is in use, so nothing more was deleted. Run it again to finish.");
  });
});
