# Hunt working sheets get a thread and a pin entry — design

Approved by the user 2026-12-10 (short design: small change).

## Intent

A hunt-level working sheet (`!add_sheet` outside a puzzle channel, or the dashboard's
hunt "Add sheet") is somewhere the team picks at something loose on the hunt site. There
is nowhere to talk about what is going on in it. Give each one a Discord thread to
discuss it in, and list the sheets in the hunt channel's pin the way a puzzle's pin lists
its extra sheets — today the hunt pin does not list them at all.

## Decisions (user)

- New hunt sheet → a thread to discuss it, opened with a link to the sheet.
- The sheets show in the hunt's pinned info message, like a puzzle's extra sheets.
- Removing a hunt sheet **archives** its thread (does not delete it).

## Approaches

- **Store the thread id on the sheet row (chosen).** One nullable column; removal finds
  the thread exactly.
- Find the thread by name at removal time — rejected: breaks once anyone renames the
  thread, and two sheets can share a base name.

## Design

- Migration `076_hunt_sheet_threads.sql`: `additional_sheets.thread_id BIGINT UNSIGNED
  NULL`. `AdditionalSheetData.thread_id: Optional[int] = None` (the generic commit
  writes every field, so migrate-before-restart, as deploy.sh does).
- `PuzzleService.add_hunt_sheet`: after the tab and row, best-effort open a public
  thread off the hunt's general channel (`hunt.channel_id`), named after the sheet,
  first message the sheet link; store the thread id; refresh the hunt pin. A Discord
  failure is logged and the sheet is still added.
- Hunt pin (`send_initial_hunt_channel_messages`): a "Working sheets" embed after the
  main one — numbered as `!list_sheets` numbers them, each a link plus its thread
  (`<#id>`) where it has one, capped with `cap_lines_for_field`.
- `PuzzleService.remove_hunt_sheet`: best-effort archive the thread, delete the row,
  refresh the hunt pin.
- Unchanged: puzzle extra sheets (no thread); existing hunt sheets get no backfilled
  thread but appear in the pin.

## Calls made by the builder

- Archive, not lock: a later post in the thread reopens it (Discord's behaviour).
- The pin refresh lives in the service (one seam for bang + web edges), unlike puzzle
  extras whose edges refresh — the service already holds the channel for the thread.
