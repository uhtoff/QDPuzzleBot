# Task 3 report
Built add_given_answers / edit_given_answer / remove_given_answer on PuzzleService (bot/core/puzzle_service.py, before update_puzzle_field), each @pushes_board(); imports: normalize_answer, GivenOnMini, AnswerData.
RED: 10 failed (AttributeError, methods missing). GREEN: tests/test_service_given_answers.py + test_service_answer_seam.py = 14 passed. ruff clean, basedpyright 0 errors.
Mutation: removing the mini guard in add made test_add_is_refused_on_a_mini fail; restored.
Files: bot/core/puzzle_service.py, tests/test_service_given_answers.py.
Notes: make_puzzle leaves answers=None, so the own-answers test sets answers=[] explicitly. Extra tests added: edit/remove refused on a mini. Remove also raises LookupError if delete returns False.
