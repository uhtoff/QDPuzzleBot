-- 093_guilds_setup_emoji.sql
-- A hub's emoji for its team servers. Discord server templates carry no emoji,
-- and a new server has 50 slots where the hub has more. So the hub keeps a
-- PINNED list of emoji names, copied first, and a number: after the pinned
-- ones a team server is filled with the hub's newest still emoji until it has
-- that many still emoji in all. !setup_server (and the dashboard's setup page)
-- does the copy; !copy_emoji does it again on a server that already exists.
-- Set by !set_setup_emoji / !set_setup_emoji_fill and on the dashboard's
-- Server settings.
--
-- guilds.setup_emoji -- the pinned names, comma-separated, in the order they
--   are copied. NULL means the hub has never set a list, and the bot then uses
--   its default (bot/core/setup_emoji.py DEFAULT_NAMES). '' is a list that was
--   cleared: no emoji is pinned.
-- guilds.setup_emoji_fill -- how many still emoji a team server is filled up
--   to, 0 to 50. 0 means pinned only.
--
-- NULL and 40 are right for every existing row. Additive: code that does not
-- know the columns keeps working (its INSERT and UPDATE leave them alone).
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'guilds'
--     AND column_name IN ('setup_emoji', 'setup_emoji_fill');
-- POST-CHECK (after the deploy has finished): expect 0.
--   SELECT COUNT(*) FROM guilds
--   WHERE setup_emoji IS NOT NULL OR setup_emoji_fill <> 40;

ALTER TABLE `guilds`
  ADD COLUMN `setup_emoji` TEXT NULL DEFAULT NULL,
  ADD COLUMN `setup_emoji_fill` INT NOT NULL DEFAULT 40;
