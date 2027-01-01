import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { PrivacyPolicy } from "./Privacy";
import { appRouteAvailableWithoutAuth } from "../App";

const render = (site: { name: string; contact: string; test_instance: boolean }) =>
  renderToStaticMarkup(
    <MantineProvider>
      <PrivacyPolicy site={site} />
    </MantineProvider>,
  );

describe("PrivacyPolicy", () => {
  it("shows the site name and contact from the site info", () => {
    const html = render({ name: "QD Puzzbot", contact: "ops@example.test", test_instance: false });
    expect(html).toContain("QD Puzzbot");
    expect(html).toContain("ops@example.test");
    expect(html).toContain("Last updated: 1 January 2027");
    expect(html).toContain("Google account linking (optional)");
    expect(html).toContain("a Google account is never required to participate");
    expect(html).toContain("do not request access to your Google Drive or store Google access tokens");
    expect(html).not.toContain("RETENTION PERIOD");
    expect(html).toContain("deleted once they are 30 days old");
    expect(html).toContain("web-server logs follow the same 30-day rule");
    expect(html).toContain("messages posted in puzzle channels and the general chats of hunts and groups (author");
    expect(html).toContain("every puzzle channel, and the general chats of hunts and groups, that you can see on the dashboard");
    expect(html).toContain("only unread counts are kept in the browser&#x27;s session storage");
    expect(html).toContain("kept with the hunt");
    expect(html).toContain("in the browser&#x27;s local storage");
    expect(html).toContain("only to open the tab. It can read a linked page&#x27;s address while you stay on it");
    expect(html).toContain("no ongoing access to hunt websites&#x27; content");
    expect(html).toContain("only when you press its toolbar button");
    expect(html).toContain("even if you cancel");
    expect(html).toContain("Choosing “Make this its page” for a puzzle or a group saves the address as its link");
    expect(html).toContain("“Show its chat here” saves nothing on the dashboard");
    expect(html).toContain("or the address of the link you right-click");
    expect(html).toContain("(or any text you have selected)");
    expect(html).toContain("and of this dashboard&#x27;s own pages");
    expect(html).toContain("choose “Link this page to…” from the right-click menu");
    expect(html).toContain("they are not in the access logs");
    expect(html).not.toContain("never reads the address");
    expect(html).toContain("only when you click the dashboard&#x27;s buttons");
  });

  it("describes the optional Discord tab access in the extension section", () => {
    const html = render({ name: "QD Puzzbot", contact: "ops@example.test", test_instance: false });
    expect(html).toContain("on your first click on the panel&#x27;s Discord link, the extension");
    expect(html).toContain("reads the addresses of your discord.com tabs");
    expect(html).toContain("It never reads their content and sends");
    expect(html).toContain("If you decline, each click opens a new tab.");
  });

  it("describes the front-tab puzzle count in the extension section", () => {
    const html = render({ name: "QD Puzzbot", contact: "ops@example.test", test_instance: false });
    expect(html).toContain("which puzzles have their sheet or");
    expect(html).toContain("The board shows only a count, never names.");
  });

  it("describes per-site page matching in the extension section", () => {
    const html = render({ name: "QD Puzzbot", contact: "ops@example.test", test_instance: false });
    expect(html).toContain("After you allow a hunt site, the extension reads the addresses of tabs on that site");
    expect(html).toContain("The matching happens in your browser");
    expect(html).toContain("only when you correct a match or use the picker, and is then logged");
    expect(html).toContain("remove a site in the extension&#x27;s Options or the browser&#x27;s extension settings");
    expect(html).toContain("never reads page content");
  });

  it("falls back to a neutral name when the site info is empty", () => {
    const html = render({ name: "", contact: "", test_instance: false });
    expect(html).toContain("Puzzbot");
    expect(html).toContain("the operator of this site");
  });
});

describe("privacy route", () => {
  it("is reachable without auth, and ordinary paths are not", () => {
    expect(appRouteAvailableWithoutAuth("/privacy")).toBe(true);
    expect(appRouteAvailableWithoutAuth("/privacy/")).toBe(true);
    expect(appRouteAvailableWithoutAuth("/")).toBe(false);
    expect(appRouteAvailableWithoutAuth("/hunts/ABC")).toBe(false);
  });
});
