### Task 4: The panel

**Files:**
- Create: `frontend/src/components/GivenMatchingPanel.tsx`, `frontend/src/components/GivenMatchingPanel.test.tsx`
- Modify: `frontend/src/components/GivenAnswersSection.tsx` (the button), `frontend/src/components/PuzzleDrawer.tsx` (the modal, and `childModalOpen` so Escape closes the modal first)

**Interfaces:**
- `<GivenMatchingPanel puzzle={Puzzle} detail={HuntDetail} layout={"desktop" | "phone"} />`: renders from `puzzle` (the live cached copy the drawer already holds) and Task 2's functions; sends through Task 3's hooks.
- Built from the hunt panel's parts where they can be shared without changing them (`rowActivate`, `ConfirmModal`, the `ExpectInput` pattern, `rowBg` colours); the hunt panel itself is not edited except to export a helper if one is needed unchanged.

- [ ] **Step 1: Mock-up for the user, before anything in this task is committed.** Build the panel (Steps 2 to 4), then screenshots from the mocked dashboard (`ops/guide-screenshots`; the stage 1 ad-hoc script at `.superpowers/sdd/2026-12-17-given-answers-stage-1/mockup/shoot-given.mjs` shows how), served on the LAN: the drawer before and after (the new button); the panel with nothing selected; an answer selected; a mini being filled; the row menu; the over-fill question; the expected-count edit; the phone layout with the bottom sheet. Wait for the user's answer and record it in this file under the step.
- [ ] **Step 2: Failing tests** (`renderToStaticMarkup`, as `MatchingPanel.test.tsx` does): both tables render the fixture's rows in order with the right cells; the default filter hides placed rows; rows carry `role="button"`, `tabindex="0"` and `aria-pressed`; the totals; no "Rebuild tab" without `can_manage`, present with it; no "Open matching tab" link without a matching sheet; the section's button absent with no minis or no given answers. Behaviour beyond markup is covered by Task 2 and Task 3's tests: the component must take every decision from those functions.
- [ ] **Step 3: Implement.** Selection state, `reconcileGivenSelection` on every render of new data, Escape clears the selection, the over-fill `ConfirmModal`, the inline expected edit, the phone tabs and bottom sheet, the ⋯ menu.
- [ ] **Step 4: `npm test`, `npm run build`; clean; skipped count unchanged.**
- [ ] **Step 5: After the user's answer: apply any changes, re-run Step 4, commit** (`feat(dashboard): sort a puzzle's given answers onto its minis`)

---

