# Changed Files

## Commits

- 3e9281a7 review doc committed
- Batch 1 DONE: 3cd345a0 G1 · 7e5aebfc G2 · 6b8d8c93 G2 group-chat path (smoke: retry half-done make-target on test hunt)
- Batch 2 DONE: 685662b3 A1 · c297aafd P1 · 6d8daa15 pins limit=None · 48969c32 M1 · b8a996e0 F1 — PUSHED staging b8a996e0
  smoke: >250-char solve; 10+ extra sheets pin; empty Links; >50 pins; matching Undo scenarios A/B/C; failed reload warning
  left: !list_sheets field can exceed 1024 (not a pin)
- Batch 3 DONE: 2e1d4e2d M3 · ac968f4a M2 · 47f28d44 web reconcile rewrite_header_rows · bcdbc208 M4 · b8cefa62 M5 · 6d52b912 M7
  notes: M2 reports a truly-gone Table (not re-created); unassigned_* ids left out of SPECIAL_ATTR (never written)
  smoke: rename/delete Feeders Table; no-op refresh writes nothing; burst → 1 trailing refresh; blank rows1-2 + Reconcile; new hunt both tabs' ids persist
- Batch 4 DONE: 6042944a G3 · c5ce99a2 G4 · 6b84dcc7 L1 · 4735c3d5 make-target expected_target_id required
  TODO later (batch 13): web delete-group should send the modal's confirmed target id (G3 gap)
  smoke: delete_round keep/all incl. empty Group; race vs swap; 2x convert_to_group; remove_answer/solve cut-short prompt doesn't block dashboard; delete_puzzle
- Batch 5 DONE: 3b236f4a A2 · e5091420 A3 · fbe6971e A4 · 3907ef3a A5 — PUSHED staging (batches 3–5)
  note A5: unquoted multi-word group + answer still needs quotes (documented)
  smoke: mark_as_complete drops 2nd tag; remove_from G2 X; Back to unassigned keeps tags; capstone convert stale placement; feeds targetless then promote; !remove_from Act 2
- Batch 6 DONE: e0411d3f X1 · c67266a8 X2 · 1838b6c0 manifest 1.3.1 (versions.json untouched; README xpi link updates at signing)
  smoke (browser): fold still works incl. no-#gid; X1 failed-lookup tab stays open; board fold; session restore
- Batch 7 DONE (S1): 50eee8a3 seam decorator refreshes_matching · 4dbaf183 delete edge triggers (48 sites → 0; _schedule_unassigned_refresh gone)
  smoke: Matching tab still updates after tag/place/solve/rename from Discord + dashboard
- Batch 8 DONE (G5): e92563df service rule + minis sweep · aef8f4d5 bang confirm + dashboard copy + docs
  note: dashboard Group dialog copy is hedged for own-category groups (exact needs a pre-check route)
  smoke: in-place meta → convert_to_group keeps sheet; !r round → confirm/cancel/delete; with a mini
- Batch 9 (S2+M6): 109fe31d extract classify_meta etc · 5ceef117 _eligible batched · 518e3fe4 ALL rule + derived glyphs + TS self-feed (+ host-glyph refresh follow-up pending)
  smoke: glyph mixed feeders 🧩; self-feed 🧩; informs-only 👑; !backfill_glyphs
  + 5ebd97da host glyph refresh on tag/untag — PUSHED staging (batches 6–9)
- Batch 10 DONE (S3): f2e592f1 Notifier.answer_written + bang · 78db0bcf web onto it, twins deleted · a315b0d0 make_target pin once
  VISIBLE CHANGE for Russ: "Channel moved to solved…" confirmations no longer follow a solve; !unsolve embed posts after the write; partial embed shows the added answer
  smoke: solve/partial/change/reopen/unsolve bang+dashboard, plain + mini (thread ends archived, minimeta pin updates); /solve slash
- Batch 11 DONE (N1): f31e0745 comments · aacd8ba5 test file renames
- Batch 12 DONE: 1ecdc79f no_meta → feeds_nothing incl. migration 072 (applied to local puzzlebot_test; !no_meta alias kept) — PUSHED staging (batches 10–12)
  next free migration: 073
- CI fix: 2199e4f0 + c9573f52 (convert bang-guard tests relied on local DB row id 7) — PUSHED c9573f52
- Batch 13a DONE: 9d902f8d · e8c7506b · 37527eae · f723edbf · 6f5c735a · b18f6646 · 059cbb43 · dfe6a68f · cb0ac0a1 (delete requires expected_target_id) · 48252719+e0585fae (!list_sheets)
  smoke: panel keyboard; undo toasts; delete dialog wording; overlay 1x fallback; !list_sheets >10
- Batch 13b DONE: ff70a7da · 6793a64e (!refresh_pins lock only for read, bounded re-render) · dd6419d8 · 683968c3 (/make_target options type, group_code) · 6737beff · 20db497c · 97e7befe · 3bc4de4a (google off gates sharing; revokes still run — Russ's call) · f160fa21 (Retry unlink) · 3390a8ac (no GROUP_CONCAT)
- Batch 13c DONE: a3af43af … 0f71befb (deploy.sh exit trap, 066 test scoped, live-DB list, 070/071 headers, test renames, dead code, test gaps, docs) — PUSHED staging (13a–13c)
  kept: _legacy_rows_from_solution (reachable); MySQLReconnector unchanged (report only)
- Follow-ups PUSHED staging fc6bfcb0: e1a2b8d0 + d0e3bef4 group/answer split (ambiguous → quote; lone word → be-more-specific; slash skips) · f90386df one per-thread DB connection (85→17 worst case; shared Plesk MariaDB max 151, peak 95) · test rename
  open: deleted Matching table → rebuild via cut-over route (awaiting Russ yes/no)
- f14283a2 !rebuild_matching / reconcile apply rebuild a tab whose Table is gone via cut-over (old tab kept as '(old N)', notes carried) — PUSHED
