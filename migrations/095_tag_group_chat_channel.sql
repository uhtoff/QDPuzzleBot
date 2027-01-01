-- tag_group.chat_channel_id -- the Discord text channel that is a group's own
--   general chat. NULL means the group has none.
--
-- Written only by TagGroupJsonDb.set_chat_channel.
--
-- NULL is right for every existing row: no group has had a chat of its own.
-- Additive: code that does not know the column still runs.
--
-- FIX FORWARD ONLY, once chats have been made. Do not go back to older code: it
-- does not know a `-general` chat, so its `!reconcile apply orphans` would
-- delete it, and its change type could delete a meta.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'tag_group'
--     AND column_name = 'chat_channel_id';
-- POST-CHECK (after the deploy has finished): the query runs, so the column is
-- there. The count is not 0: at start-up the bot records the chat of each older
-- group whose channel it finds (mostly plain groups). It is 0 only if there is
-- no such channel, and grows as groups are made or !reconcile gives them one.
--   SELECT COUNT(*) FROM tag_group WHERE chat_channel_id IS NOT NULL;

ALTER TABLE `tag_group`
  ADD COLUMN `chat_channel_id` BIGINT UNSIGNED NULL DEFAULT NULL,
  ADD INDEX `idx_tag_group_chat_channel` (`chat_channel_id`);
