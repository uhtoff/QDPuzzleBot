import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { replaceShortcodes } from "../src/lib/emoji.js";
import { tokenise, embedLines, emojiUrl, rewriteMentions, notificationText } from "../src/lib/discordText.js";
import { isBlank } from "../src/lib/format.js";

describe("shortcodes", () => {
  it("known replaced, unknown literal, adjacent", () => {
    expect(replaceShortcodes(":pencil: Clue :nope: :x::tada:")).toBe("📝 Clue :nope: ❌🎉");
  });
  it("tokenise: not inside code spans, but in plain and bold", () => {
    expect(tokenise(":x: `:x:` **:tada:**")).toEqual([
      { text: "❌ " }, { text: ":x:", code: true }, { text: " " }, { text: "🎉", bold: true },
    ]);
  });
  it("notification text replaces them", () => {
    expect(notificationText({ author_name: "Bot", content: ":pencil: Clue logged from **Cap**." })).toBe("Bot: 📝 Clue logged from Cap.");
  });
});

// Every shortcode the bot writes must be in the table, or the panel shows it as text
// (":arrows_counterclockwise:" did, 2026-12-03). Scans bot/ for ":name:" in the source; the
// names in IGNORED are Sphinx roles and URL schemes in docstrings, not emoji.
describe("the bot's shortcodes", () => {
  const IGNORED = new Set(["class", "func", "meth", "https", "http", "attr", "mod"]);
  const walk = (dir) =>
    readdirSync(dir, { withFileTypes: true }).flatMap((d) =>
      d.isDirectory() ? walk(join(dir, d.name)) : d.name.endsWith(".py") ? [join(dir, d.name)] : []);
  const botDir = fileURLToPath(new URL("../../bot", import.meta.url));
  const names = new Set();
  for (const f of walk(botDir)) for (const m of readFileSync(f, "utf8").matchAll(/:([a-z0-9_]+):/g)) names.add(m[1]);
  it("finds them (the scan is live)", () => {
    expect(names.has("white_check_mark")).toBe(true);
  });
  it("are all replaced", () => {
    const missing = [...names].filter((n) => !IGNORED.has(n) && replaceShortcodes(`:${n}:`) === `:${n}:`);
    expect(missing).toEqual([]);
  });
});

describe("custom emoji", () => {
  it("static and animated segments", () => {
    const segs = tokenise("a <:foo:123> <a:bar:456>", undefined);
    expect(segs[1]).toEqual({ text: ":foo:", emoji: { name: "foo", id: "123", animated: false } });
    expect(segs[3]).toEqual({ text: ":bar:", emoji: { name: "bar", id: "456", animated: true } });
    expect(emojiUrl(segs[1].emoji)).toBe("https://cdn.discordapp.com/emojis/123.png?size=32");
    expect(emojiUrl(segs[3].emoji)).toBe("https://cdn.discordapp.com/emojis/456.gif?size=32");
  });
  it("non-digit id stays text", () => {
    expect(tokenise("<:foo:abc>")).toEqual([{ text: "<:foo:abc>" }]);
  });
  it("rewriteMentions keeps them only on request", () => {
    expect(rewriteMentions("<:foo:1>")).toBe(":foo:");
    expect(rewriteMentions("<:foo:1>", undefined, { keepCustomEmoji: true })).toBe("<:foo:1>");
  });
});

describe("embedLines", () => {
  it("title, description, fields, footer in order", () => {
    expect(embedLines({ title: "T", description: "D", fields: [{ name: "n", value: "v" }, { name: "", value: "" }], footer: "F" })).toEqual([
      { kind: "title", text: "T" }, { kind: "description", text: "D" }, { kind: "field", text: "n: v" }, { kind: "footer", text: "F" },
    ]);
  });
  it("empty embed has no lines", () => expect(embedLines({ color: 5 })).toEqual([]));
});

describe("isBlank", () => {
  it("blank only with no text, embed lines or attachments", () => {
    expect(isBlank({ content: "  ", embeds: [], attachments: [] })).toBe(true);
    expect(isBlank({ content: "", embeds: [{ color: 1 }] })).toBe(true);
    expect(isBlank({ content: "", embeds: [{ title: "x" }] })).toBe(false);
    expect(isBlank({ content: "hi" })).toBe(false);
    expect(isBlank({ content: "", attachments: [{}] })).toBe(false);
  });
});
