import type { GivenAnswer, MiniPuzzle, Puzzle } from "../types";
import { mk } from "./matchingFixture";

// The shared fixture for the given-answers panel's decisions: a parent "Soup Test"
// with three minis and five given answers.
export const SOUP = 1;
export const SPLIT_PEA = 11, OXTAIL = 12, MOCK_TURTLE = 13;
export const ARIEL = 5, BAKER = 6, CAROL = 7, DELTA = 8, MOCK_SOUP = 9;

export const given = (id: number, answer: string, position: number, placed_on: number[] = [], feeds_nothing = false): GivenAnswer => ({
  id, answer, position, feeds_nothing, placed_on,
});

export const mini = (id: number, name: string, given_expected: number | null, confirmed: boolean): MiniPuzzle => ({
  ...mk(id, name), image_media_ids: [], given_expected, given_expected_confirmed: confirmed,
});

/** A fresh object each call. Split Pea expects 2 (confirmed), Oxtail 1 (a guess), Mock Turtle has no count.
 *  ARIEL on Split Pea; BAKER on Split Pea and Oxtail; CAROL feeds nothing; DELTA unplaced; MOCK TURTLE SOUP on Mock Turtle. */
export function givenFixture(overrides: Partial<Puzzle> = {}): Puzzle {
  return mk(SOUP, "Soup Test", {
    mini_puzzles: [
      mini(SPLIT_PEA, "Split Pea", 2, true),
      mini(OXTAIL, "Oxtail", 1, false),
      mini(MOCK_TURTLE, "Mock Turtle", null, true),
    ],
    given_answers: [
      given(ARIEL, "ARIEL", 1, [SPLIT_PEA]),
      given(BAKER, "BAKER", 2, [SPLIT_PEA, OXTAIL]),
      given(CAROL, "CAROL", 3, [], true),
      given(DELTA, "DELTA", 4, []),
      given(MOCK_SOUP, "MOCK TURTLE SOUP", 5, [MOCK_TURTLE]),
    ],
    ...overrides,
  });
}
