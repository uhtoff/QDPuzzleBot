import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { SettingsForm } from "./GuildSettings";
import type { GuildSettingsResponse } from "../types";

const BUTTON = "Copy emoji from the hub";

function render(canCopy: boolean): string {
  const data: GuildSettingsResponse = {
    guild: { id: 1, guild_snowflake: "123", guild_name: "Team A" },
    settings: {
      discord_bot_channel: "bot-commands",
      drive_parent_id: null,
      discord_use_voice_channels: false,
      website_url: null,
      template_link: null,
      multi_team_category: "",
      archive_category: "",
      setup_emoji: [],
      setup_emoji_fill: 40,
      admin_role_ids: [],
      organiser_role_ids: [],
    },
    tiers: { admin: { pinned: true, role_ids: [] }, organiser: { pinned: true, role_ids: [] } },
    roles: [],
    categories: [],
    emoji: [],
    can_copy_emoji: canCopy,
    your_role_ids: [],
  };
  return renderToStaticMarkup(
    <MantineProvider>
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <SettingsForm data={data} guildId={1} />
        </MemoryRouter>
      </QueryClientProvider>
    </MantineProvider>,
  );
}

// The dashboard's !copy_emoji. The server says whether this is a team server
// linked to a hub; a hub's own page, or an unlinked server's, has no button.
describe("Copy emoji from the hub", () => {
  it("is offered on a team server linked to a hub", () => {
    expect(render(true)).toContain(BUTTON);
  });

  it("is not shown anywhere else", () => {
    const html = render(false);
    expect(html).not.toContain(BUTTON);
    // The rest of the Team servers card is still there.
    expect(html).toContain("Team-server template link");
  });
});
