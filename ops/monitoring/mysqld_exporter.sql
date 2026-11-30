-- Run as the MariaDB admin (on the Plesk box: `plesk db` or `mysql -uadmin -p"$(cat /etc/psa/.psa.shadow)"`).
-- MariaDB >= 10.5 (prod is 10.11): BINLOG MONITOR / SLAVE MONITOR replace REPLICATION CLIENT.
-- Replace CHANGE_ME with the password in /etc/mysqld_exporter/.my.cnf. (INSTALL.md's root block runs these same statements itself via `plesk db`; this file is the manual fallback.)
-- No grants on any puzzbot schema.
CREATE USER IF NOT EXISTS 'exporter'@'localhost' IDENTIFIED BY 'CHANGE_ME' WITH MAX_USER_CONNECTIONS 3;
ALTER USER 'exporter'@'localhost' IDENTIFIED BY 'CHANGE_ME' WITH MAX_USER_CONNECTIONS 3;
GRANT PROCESS, BINLOG MONITOR, SLAVE MONITOR ON *.* TO 'exporter'@'localhost';
GRANT SELECT ON performance_schema.* TO 'exporter'@'localhost';
