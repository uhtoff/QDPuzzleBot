/** A hub's emoji for its team servers (Server settings): the pinned list is a
 *  list of this server's emoji names, in the order they are copied. */

/** A new server's still-emoji slots; the fill number's upper limit. */
export const MAX_EMOJI_FILL = 50;

/** Pinned names this server no longer has an emoji for, in list order. */
export function missingEmoji(pinned: string[], available: string[]): string[] {
  const have = new Set(available);
  return pinned.filter((name) => !have.has(name));
}

/** What the picker offers: this server's emoji, then any pinned name it no
 *  longer has, so a stale name is still shown and can be removed. */
export function emojiChoices(available: string[], pinned: string[]): string[] {
  return [...available, ...missingEmoji(pinned, available)];
}

/** What the page says once a copy from the hub has started. The copy runs on
 *  the server for a minute or two, so this says where its result will appear. */
export function copyStartedMessage(hub: string, channel: string): string {
  return `Copying emoji from ${hub}. The result will be posted in #${channel}.`;
}

/** Same names in the same order (the order is the copy order, so it counts). */
export function sameNames(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((name, i) => name === b[i]);
}
