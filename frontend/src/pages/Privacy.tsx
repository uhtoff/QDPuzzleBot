import { useEffect } from "react";
import { Anchor, Container, List, Stack, Text, Title } from "@mantine/core";
import { useSiteInfo } from "../api";
import { DEFAULT_SITE, type SiteInfo } from "../lib/siteInfo";

/** The public privacy policy at /privacy. Reachable without login (App.tsx
 *  routes it before the auth gate); the site name and contact come from
 *  /api/auth/site. */
export default function Privacy() {
  const { data } = useSiteInfo();
  const site = data ?? DEFAULT_SITE;

  useEffect(() => {
    document.title = `Privacy — ${site.name || DEFAULT_SITE.name}`;
  }, [site]);

  return <PrivacyPolicy site={site} />;
}

export function PrivacyPolicy({ site }: { site: SiteInfo }) {
  const name = site.name || DEFAULT_SITE.name;
  return (
    <Container size="sm" py="xl">
      <Stack gap="md">
        <Title order={1}>Privacy policy</Title>
        <Text c="dimmed" size="sm">
          Last updated: 1 January 2027
        </Text>

        <Title order={3}>Who runs this</Title>
        <Text>
          {name}
          {site.contact ? (
            <>
              , contact {site.contact}.
            </>
          ) : (
            "."
          )}
        </Text>

        <Title order={3}>Dashboard sign-in</Title>
        <Text>
          You sign in with Discord OAuth. We receive your Discord user id, username, display
          name and avatar, and use your server memberships and roles to decide which hunts you
          can see. A session cookie keeps you signed in.
        </Text>

        <Title order={3}>Google account linking (optional)</Title>
        <Text>
          You may optionally link a Google account from your profile menu so your name appears on
          Google Sheets cursors instead of &ldquo;Anonymous Animal&rdquo;; a Google account is
          never required to participate. Linking uses Google OAuth with the <code>openid</code>{" "}
          and <code>email</code> scopes only — we do not request access to your Google Drive or
          store Google access tokens. We store your verified Google account identifier and email
          alongside your Discord user id, and record which active hunt folders or spreadsheets
          have been shared with that email (including the Drive permission id) so we avoid
          duplicate shares. Sharing adds your Google email address to the sharing list of those
          folders or spreadsheets, where other people who can open them may see it. Unlinking
          deletes your stored Google account link and best-effort revokes your individual Drive
          permissions on active hunts.
        </Text>

        <Title order={3}>Team Discord servers</Title>
        <Text>
          When you join or leave a team&apos;s Discord server, the bot keeps a record of it: who
          you are (your Discord user id and display name at the time), which server, when it
          happened, and any change to your roles there, including who made the change when
          that is known. This is the hunt&apos;s access log, and it is kept with the hunt.
        </Text>

        <Title order={3}>Discord messages</Title>
        <Text>
          If the message bridge is enabled, messages posted in puzzle channels and the general
          chats of hunts and groups (author name and avatar, text, embeds and attachments) are
          stored on the server so the dashboard can show chat and keep a hunt archive.
          Attachments are downloaded to the server.
        </Text>

        <Title order={3}>Browser extension (Puzzle Chat, for Chrome and Firefox)</Title>
        <List spacing="xs">
          <List.Item>
            It reads the address of Google Sheets tabs and of this dashboard&apos;s own pages,
            and sends each sheet&apos;s id to this dashboard to find the matching puzzle.
          </List.Item>
          <List.Item>
            It also reads the address and title of the page you are on, or the address of the
            link you right-click, but only when you press its toolbar button, use its shortcut
            (Alt+Shift+L) or choose &ldquo;Link this page to&hellip;&rdquo; from the
            right-click menu, and only until that tab navigates.
          </List.Item>
          <List.Item>
            When the &ldquo;Link this page to&hellip;&rdquo; picker opens, it sends that address
            and the page&apos;s title (or any text you have selected) to this dashboard, to find the hunt and rank its puzzles and groups. This happens
            before you choose, and even if you cancel. Choosing &ldquo;Make this its page&rdquo;
            for a puzzle or a group saves the address as its link. On a hunt site you have
            allowed, &ldquo;Show its chat here&rdquo; saves nothing on the dashboard: it only sets
            which chat the panel shows for this page, and the choice may be logged
            as a correction.
          </List.Item>
          <List.Item>It shows that puzzle&apos;s or group&apos;s chat.</List.Item>
          <List.Item>
            While you are signed in, it tells this dashboard which puzzles have their sheet or
            puzzle page in the front tab of your browser windows, so the board can show how many
            people are working on each puzzle. The board shows only a count, never names. The
            dashboard keeps this in memory only, and drops it when you close the browser or move
            to another tab.
          </List.Item>
          <List.Item>
            While you are signed in, the extension receives live message notifications for every
            puzzle channel, and the general chats of hunts and groups, that you can see on the
            dashboard, not just the puzzle open in the panel. It uses them only to show
            chat, the unread count and optional notifications. Message content is held in memory only; only unread counts are kept in the browser&apos;s session storage.
            Nothing is sent anywhere else.
          </List.Item>
          <List.Item>
            Replies you send are posted to Discord by the bot under your server name and avatar.
          </List.Item>
          <List.Item>
            It stores its settings (dashboard address, notifications on or off) in the
            browser&apos;s sync storage, its working state (which tab is which puzzle, including
            the hunt pages it opened for you, and unread counts) in the browser&apos;s session
            storage, which is cleared when the browser closes, and the colour it gave each
            puzzle group&apos;s browser tab group (by group name) in the browser&apos;s local storage.
          </List.Item>
          <List.Item>
            It can open a hunt&apos;s sheets and puzzle pages, gather them into named tab
            groups, and close the tabs of solved puzzles, only when you click the
            dashboard&apos;s buttons or links. When you click a puzzle page link, it receives
            that page&apos;s address from the dashboard only to open the tab. It can read a
            linked page&apos;s address while you stay on it, but it has no ongoing access to
            hunt websites&apos; content.
          </List.Item>
          <List.Item>
            After you allow a hunt site, the extension reads the addresses of tabs on that site, to show the matching puzzle&apos;s
            chat on every page of it and to close solved puzzles&apos; pages. You allow a site from
            a button in the panel or in Options, never at install. The matching
            happens in your browser. An address (with the page title) is sent to this dashboard only
            when you correct a match or use the picker, and is then logged. You can remove a site
            in the extension&apos;s Options or the browser&apos;s extension settings. The
            extension never reads page content.
          </List.Item>
          <List.Item>
            If you allow it, on your first click on the panel&apos;s Discord link, the extension
            reads the addresses of your discord.com tabs, so that link switches to a tab already on
            that channel instead of opening another. It never reads their content and sends
            nothing anywhere. If you decline, each click opens a new tab. You can remove it in the
            browser&apos;s extension settings.
          </List.Item>
          <List.Item>It loads avatars and custom emoji images from Discord&apos;s CDN.</List.Item>
          <List.Item>
            It does not read other sites&apos; contents, the page contents of Sheets, or your
            browsing history, beyond the addresses of tabs on hunt sites you have allowed.
          </List.Item>
        </List>

        <Title order={3}>What we don&apos;t do</Title>
        <Text>
          We do not sell or share data, show advertising, or use analytics or tracking.
        </Text>

        <Title order={3}>Retention and deletion</Title>
        <Text>
          Chat and archive data are kept for the life of the hunt archive. Server logs record the
          addresses requested (for the extension, that includes the sheet id it asks about; the
          page address and title travel in the request body, so they are not in the access logs)
          and may include IP addresses. Server logs are deleted once they are 30 days old, and the hosting
          control panel&apos;s web-server logs follow the same 30-day rule (the operator configures
          that).
          To request deletion or a copy of your data, contact{" "}
          {site.contact || "the operator of this site"}.
        </Text>

        <Title order={3}>Changes</Title>
        <Text>This page will be updated as things change; the date at the top shows when.</Text>

        <Anchor href="/">Back to {name}</Anchor>
      </Stack>
    </Container>
  );
}
