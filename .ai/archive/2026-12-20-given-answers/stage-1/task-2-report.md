# Task 2 report
Built bot/core/given.py (MAX_GIVEN_PER_PASTE=200 commented as a guess, TooManyGiven, GivenOnMini, parse_given, given_key, duplicates, without_duplicates, find_given) and tests/test_given_rules.py (12 tests: brief's 11 plus an exactly-200 boundary).
RED: ModuleNotFoundError: No module named 'bot.core.given' (collection error).
GREEN: 12 passed. ruff clean; basedpyright 0 errors.
Commit: 9919a721. Not mutation-tested. Self-review: diff matches brief; GivenOnMini has no logic; None given_answers treated as empty.
