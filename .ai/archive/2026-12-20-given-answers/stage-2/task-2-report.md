# Task 2 report
Built given_count (matching.py), find_given_by_text, MiniAndGiven, split_mini_and_given (given.py); tests in tests/test_given_matching.py (new) and tests/test_given_rules.py (incl. Split/Split Pea longest-wins case).
RED run not captured separately (implementation written alongside tests); falsifiability shown by mutation instead.
GREEN: pytest tests/test_given_matching.py tests/test_given_rules.py tests/test_matching.py -> 63 passed. ruff clean; basedpyright 0 errors.
Mutations: (1) given_count counting every answer -> 2 given_count tests red; (2) digit rule overriding a mini's name -> test_split_a_mini_named_with_a_number_wins_over_the_number red. Both restored.
Concern: none.
