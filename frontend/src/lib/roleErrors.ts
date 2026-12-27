/** A refused role change, in words. Unknown codes are shown as they are. */
export function roleErrorMessage(error: unknown): string {
  const code = (error as { slug?: string })?.slug ?? (error as Error)?.message ?? "";
  const words: Record<string, string> = {
    role_not_found: "That role no longer exists.",
    role_not_allowed: "That role can't be used as a team role.",
    role_is_admin: "That is an admin role: everyone who clicks Join in the lobby would become an admin.",
    hunt_archived: "The hunt is archived. Unarchive it first.",
    role_empty: "Nobody is in that role, so nobody could see the hunt.",
    not_a_member: "You need to be on that server to do this.",
    hub_unavailable: "You need to be an admin on the hub to archive to it.",
    confirm_mismatch: "The name didn't match.",
    use_hub_archive: "A team hunt is archived to its hub.",
  };
  return words[code] ?? code;
}
