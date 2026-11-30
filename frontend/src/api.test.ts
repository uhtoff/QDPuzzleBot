import { describe, expect, it } from "vitest";
import { deleteRoundBody, friendlyError } from "./api";

describe("friendlyError sheet-mode slugs", () => {
  it("explains each sheet-mode refusal in plain English", () => {
    expect(friendlyError({ error: "sheet_mode_locked" }, 409)).toBe(
      "This hunt already has puzzles or groups, so its sheet mode can't be changed.",
    );
    expect(friendlyError({ error: "files_mode_no_solved_sheet" }, 409)).toBe(
      "Hunts with one spreadsheet per puzzle don't use a solved spreadsheet.",
    );
    expect(friendlyError({ error: "bad_sheet_mode" }, 400)).toMatch(/tabs or files/);
    expect(friendlyError({ error: "sheet_mode_failed" }, 502)).toMatch(/sheet mode/);
  });

  it("still falls back to the raw slug for an unknown error", () => {
    expect(friendlyError({ error: "something_new" }, 500)).toBe("something_new");
  });
});

describe("friendlyError teams_still_playing", () => {
  it("shows the server's message, with a fallback", () => {
    const msg = "2 team(s) are still playing **Big Hunt** — archive their servers to the hub first.";
    expect(friendlyError({ error: "teams_still_playing", message: msg }, 409)).toBe(msg);
    expect(friendlyError({ error: "teams_still_playing" }, 409)).toMatch(/archive their servers/);
  });
});

describe("friendlyError voice slugs", () => {
  it("explains each create-voice refusal", () => {
    expect(friendlyError({ error: "solved" }, 409)).toBe("This puzzle is solved — no new voice channel.");
    expect(friendlyError({ error: "no_hunt_category" }, 409)).toBe(
      "Can't find the hunt's category to copy permissions from.",
    );
    expect(friendlyError({ error: "archived" }, 409)).toMatch(/archived/);
  });
});

describe("friendlyError placement slugs", () => {
  it("has copy for the placement slugs", () => {
    for (const slug of ["no_target", "not_placed", "mini_answer", "cannot_on_meta"]) {
      expect(friendlyError({ error: slug }, 400)).not.toBe(slug);
    }
  });
  it("gives a placement refused for a mini its own text, not the voice one", () => {
    expect(friendlyError({ error: "mini_answer" }, 400)).toBe(
      "A mini-puzzle's answers feed its minimeta.",
    );
    expect(friendlyError({ error: "mini" }, 409)).toBe(
      "Minis share their minimeta's voice channel.",
    );
  });
});

describe("friendlyError answers slugs", () => {
  it("names the shortfall for answers_short", () => {
    expect(friendlyError({ error: "answers_short", have: 2, expected: 3 }, 409)).toBe(
      "This puzzle is expecting 3 answers and this would only be the 2nd.",
    );
  });
  it("names the limit for answer_too_long", () => {
    expect(friendlyError({ error: "answer_too_long", max: 250 }, 400)).toBe(
      "That answer is too long — an answer can be at most 250 characters.",
    );
  });
  it("has copy for the other answer slugs", () => {
    for (const slug of ["bad_count", "bad_answer", "answer_not_found", "change_needs_one",
                        "answer_too_long"]) {
      expect(friendlyError({ error: slug }, 400)).not.toBe(slug);
    }
  });
});

describe("friendlyError make-target slugs", () => {
  it("explains a target that changed while the user was choosing", () => {
    expect(friendlyError({ error: "target_changed" }, 409)).toBe(
      "This group's target changed while you were choosing — nothing was changed. Refresh and try again.");
  });
});

describe("deleteRoundBody", () => {
  it("sends the target the dialog showed, and null for none", () => {
    expect(deleteRoundBody({ target_puzzle_id: 42 }, true)).toEqual(
      { keep_puzzles: true, expected_target_id: 42 });
    expect(deleteRoundBody({ target_puzzle_id: 0 }, false)).toEqual(
      { keep_puzzles: false, expected_target_id: null });
    expect(deleteRoundBody({ target_puzzle_id: null }, true).expected_target_id).toBeNull();
  });
});
