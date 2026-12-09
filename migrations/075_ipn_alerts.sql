-- 075_ipn_alerts.sql
-- ipn_alerts: puzzle channels that have had their IPN alert. 26 said in a puzzle's channel
-- (or a mini's thread) sounds the alert once per channel, ever (user, 2026-12-09); a row here
-- means it has fired. Other channels never fire from chat. !ipn by hand is not recorded.
--
-- PRE-FLIGHT: none needed. A new table, nothing reads it until this commit's code runs, and
-- deploy.sh migrates before the restart.
CREATE TABLE IF NOT EXISTS `ipn_alerts` (
  `channel_id` BIGINT UNSIGNED NOT NULL,
  `alerted_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`channel_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
