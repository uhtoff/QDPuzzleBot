# Task 3 report: hooks

Files: frontend/src/api.ts, frontend/src/api.test.ts. Commit on given-answers-4 (not pushed).

## Built (api.ts)
- friendlyError: bad_count (max-aware), bad_mini, bad_mode/bad_request, not_a_mini, no_given_answers.
- withGivenState (exported), setGivenState, per-(uid,puzzleId) in-flight counter (givenInFlight, flightStart/flightEnd), placementOptions (internal, beside givenOptions), placeGivenOptions/usePlaceGiven, givenFeedsNothingOptions/useGivenFeedsNothing, setGivenExpectedOptions/useSetGivenExpected, rebuildGivenMatchingOptions/useRebuildGivenMatching (rejects on ok:false with the pinned sentence; onSuccess invalidates ["hunt", uid]). All *Options exported. Stage 1 hooks untouched.

## Overlap handling
onMutate increments the count first (before the await), snapshots, writes `shown`. onSuccess writes the server list+minis only when count <= 1. onError restores the snapshot only when count <= 1; toasts always. onSettled decrements, and invalidates only when the count reaches 0 (so a refetch cannot land between two in-flight requests and overwrite the later optimistic state; slightly stricter than "just invalidate").
- Scenario 1: A and B in flight (count 2). A's success is skipped, cache still shows A+B placements; A settles (count 1, no invalidate); B's success (count 1) writes B's response; B settles (count 0, invalidate).
- Scenario 2: A fails with B in flight: no restore, B's optimistic placement stays, one toast; B's later success writes the final list. Test also covers a later mutation after counts reach zero acting as a single one (restores on its own failure).
- The stage 1 hooks could share the counter; left alone as asked.

## RED / GREEN (frontend/, npx vitest run src/api.test.ts)
RED (api.ts reverted to HEAD): Tests 14 failed | 21 passed (35). GREEN: 35 passed.
Full: npm test 1053 passed, 0 skipped (83 files; previous 1039 + 14 new). npm run build OK.

## Mutations (each restored)
(a) onSuccess guard always writes: red = "two placements in flight: first response does not wipe the second" and "counts return to zero". Removing the onError guard instead: red = "first fails while second in flight".
(b) withGivenState ignoring the mini id match: red = withGivenState "updates every copy ... only the named minis" (plus 4 placement tests).
(c) rebuild hook resolving on ok:false: red = "rejects a 200 that says ok: false".

## Concerns
None blocking. Tests were written after the implementation in one pass; RED was shown by reverting api.ts to HEAD.
