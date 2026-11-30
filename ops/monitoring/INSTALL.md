# Prometheus on the Plesk box

Installs Prometheus + node_exporter + mysqld_exporter, all on 127.0.0.1, for the
dashboard's root-only Load page. Russ runs the root steps; nothing here is run by an agent.

| Thing | Listens on | Prometheus job / instance |
|---|---|---|
| live bot metrics | 127.0.0.1:9101 | `puzzbot` / `live` |
| test bot metrics | 127.0.0.1:9102 | `puzzbot` / `test` |
| node_exporter | 127.0.0.1:9100 | `node` |
| mysqld_exporter | 127.0.0.1:9104 | `mysqld` |
| Prometheus | 127.0.0.1:9090 | (retention 90d, data `/var/lib/prometheus`) |

Pinned releases (linux-amd64, sha256 from each release's `sha256sums.txt`):
prometheus 3.16.0, node_exporter 1.13.1, mysqld_exporter 0.21.0.

## 0. Pre-checks (read-only, no root needed)

```sh
ss -ltn | grep -E ':(9090|9100|9104|9101|9102)\b' || echo "ports all free"
free -m
# Anything from an earlier/hand-made install?
ls -ld /etc/prometheus /var/lib/prometheus /etc/mysqld_exporter 2>&1 | grep -v 'No such' || true
ls -l /usr/local/bin/{prometheus,promtool,node_exporter,mysqld_exporter} 2>&1 | grep -v 'No such' || true
ls -l /etc/systemd/system/{prometheus,node_exporter,mysqld_exporter}.service 2>&1 | grep -v 'No such' || true
getent passwd prometheus node_exporter mysqld_exporter || echo "no such users yet"
# Plesk's Monitoring extension (Grafana + its own collector) may already be installed
plesk bin extension --list 2>/dev/null | grep -i -E 'monitoring|grafana' || echo "no Plesk monitoring ext listed"
ss -ltnp 2>/dev/null | grep -i -E 'grafana|prometheus|node_exporter' || true
systemctl list-units --all 2>/dev/null | grep -i -E 'grafana|sw-collectd|prometheus|node_exporter' || true
```

If a hand-installed Prometheus/exporter exists, or anything already holds 9090/9100/9104,
STOP: this block would overwrite its binaries, config and unit files. Pick other ports
(edit the unit files, `prometheus.yml`, and `metrics.prometheus_url` in the bot configs)
or remove the old install first. Prometheus wants roughly 300-500 MB RAM at this scale.

## 1. Root install block

Run from the checkout containing `ops/monitoring/` (sudo keeps the working directory, so
the block finds the files via `$PWD`). Idempotent and safe to re-run: no password is passed
through any command line or environment. On first run the block generates the exporter
password, writes it to `/etc/mysqld_exporter/.my.cnf` (0600), and creates the MariaDB user
via `plesk db` (which logs in as admin itself). Re-runs reuse the password already in
`.my.cnf`. `/usr/local/bin` is not on sudo's PATH, so promtool is called by full path. Services restart only if `promtool check config` passes.

```sh
cd /path/to/puzzbot   # the checkout containing ops/monitoring
sudo sh <<'EOS'
set -eu
REPO=$PWD
P=3.16.0; N=1.13.1; M=0.21.0
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT; cd "$W"
base=https://github.com
curl -fsSLO $base/prometheus/prometheus/releases/download/v$P/prometheus-$P.linux-amd64.tar.gz
curl -fsSLO $base/prometheus/node_exporter/releases/download/v$N/node_exporter-$N.linux-amd64.tar.gz
curl -fsSLO $base/prometheus/mysqld_exporter/releases/download/v$M/mysqld_exporter-$M.linux-amd64.tar.gz
cat > SHA256SUMS <<'SUMS'
68727009472a2c02e1ff7f062fd5b3e637285bffc8fc2d340c76fb449d6e0f34  prometheus-3.16.0.linux-amd64.tar.gz
5c00c5234f1ee45900b25539a5a0ab82146a098c15c16a4ec3bc855b597a6477  node_exporter-1.13.1.linux-amd64.tar.gz
dc38d4173ab07d1e2ec8699a3957d29d31c0b9619822cc3a451771c468f704c7  mysqld_exporter-0.21.0.linux-amd64.tar.gz
SUMS
sha256sum -c SHA256SUMS
for f in *.tar.gz; do tar xzf "$f"; done

for u in prometheus node_exporter mysqld_exporter; do
  id "$u" >/dev/null 2>&1 || useradd --system --no-create-home --shell /sbin/nologin "$u"
done
install -m 0755 prometheus-$P.linux-amd64/prometheus prometheus-$P.linux-amd64/promtool /usr/local/bin/
install -m 0755 node_exporter-$N.linux-amd64/node_exporter /usr/local/bin/
install -m 0755 mysqld_exporter-$M.linux-amd64/mysqld_exporter /usr/local/bin/

install -d -m 0755 /etc/prometheus
install -d -m 0750 -o prometheus -g prometheus /var/lib/prometheus
install -m 0644 "$REPO/ops/monitoring/prometheus.yml" /etc/prometheus/prometheus.yml

# Exporter credentials: generate once, reuse on re-runs. Password is hex (quote-safe).
install -d -m 0750 -o mysqld_exporter -g mysqld_exporter /etc/mysqld_exporter
CNF=/etc/mysqld_exporter/.my.cnf
if [ -s "$CNF" ] && grep -q '^password=.' "$CNF"; then
  PW=$(sed -n 's/^password=//p' "$CNF")
else
  PW=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
  SOCK=$(plesk db -Ne 'select @@socket' 2>/dev/null || true)
  [ -n "$SOCK" ] || SOCK=/var/lib/mysql/mysql.sock
  umask 077
  printf '[client]\nuser=exporter\npassword=%s\nsocket=%s\n' "$PW" "$SOCK" > "$CNF"
  umask 022
fi
chown mysqld_exporter:mysqld_exporter "$CNF"; chmod 0600 "$CNF"

# MariaDB user: SQL built with builtin printf, piped to `plesk db` (logs in as admin).
# Same statements as mysqld_exporter.sql. Password never appears in any argv.
printf "%s\n" \
  "CREATE USER IF NOT EXISTS 'exporter'@'localhost' IDENTIFIED BY '$PW' WITH MAX_USER_CONNECTIONS 3;" \
  "ALTER USER 'exporter'@'localhost' IDENTIFIED BY '$PW' WITH MAX_USER_CONNECTIONS 3;" \
  "GRANT PROCESS, BINLOG MONITOR, SLAVE MONITOR ON *.* TO 'exporter'@'localhost';" \
  "GRANT SELECT ON performance_schema.* TO 'exporter'@'localhost';" \
  | plesk db

for s in prometheus node_exporter mysqld_exporter; do
  install -m 0644 "$REPO/ops/monitoring/$s.service" /etc/systemd/system/$s.service
done
systemctl daemon-reload
/usr/local/bin/promtool check config /etc/prometheus/prometheus.yml \
  && systemctl enable node_exporter mysqld_exporter prometheus \
  && systemctl restart node_exporter mysqld_exporter prometheus \
  && echo "INSTALL OK"
EOS
```

If `plesk db` is unavailable, create the user by hand from `mysqld_exporter.sql` (replace
`CHANGE_ME` with the password in `/etc/mysqld_exporter/.my.cnf`). Fallback, ASSUMPTION
(Plesk normally keeps the admin password in `/etc/psa/.psa.shadow`; not verified on this
box), keeping passwords out of argv via a temporary defaults file:

```sh
sudo sh -c 'umask 077; printf "[client]\nuser=admin\npassword=%s\n" "$(cat /etc/psa/.psa.shadow)" > /root/.adm.cnf'
sudo sh -c 'mysql --defaults-extra-file=/root/.adm.cnf < /path/to/filled-in.sql; rm -f /root/.adm.cnf'
```

The filled-in copy of `mysqld_exporter.sql` holds the exporter's password: delete it once
the user exists (`shred -u /path/to/filled-in.sql`, or `rm -f`), and never commit it.

Grants: `PROCESS`, `BINLOG MONITOR`, `SLAVE MONITOR` on `*.*`, `SELECT` on
`performance_schema.*`, 3-connection cap, nothing on puzzbot schemas. These are the
MariaDB >= 10.5 names (prod is 10.11); MySQL 8 would use `REPLICATION CLIENT`.

## 2. Per-bot config.json
Add to each bot's `config.json` (keys are optional; defaults are off). `metrics` is a
TOP-LEVEL key, a sibling of `web`; `root_user_ids` goes INSIDE `web`:

Live bot:
```json
{
  "metrics": {"enabled": true, "port": 9101, "instance": "live"},
  "web": {
    "root_user_ids": ["<Uhtoff's Discord user id>"]
  }
}
```
Test bot: same but `"port": 9102, "instance": "test"`.

Do not nest `metrics` inside `web`: it is ignored there and metrics silently stay off (the
bot logs a warning at startup if it finds one). Merge `root_user_ids` into the existing
`web` object if one exists. To copy the id: Discord
Settings -> Advanced -> Developer Mode on, then right-click the user -> Copy User ID.
Then restart each bot (a push does this; for test use `systemctl --user restart puzzbot`).

## 3. Verify

```sh
curl -s 127.0.0.1:9090/api/v1/targets | python3 -c '
import sys, json
for t in json.load(sys.stdin)["data"]["activeTargets"]:
    print(t["labels"]["job"], t["labels"]["instance"], t["health"])'
# expect 4 lines, all "up":  puzzbot live / puzzbot test / mysqld 127.0.0.1:9104 / node 127.0.0.1:9100
q() { curl -s --get 127.0.0.1:9090/api/v1/query --data-urlencode "query=$1"; echo; }
q 'up{job="puzzbot"}'                              # two series: instance live, test
q 'mysql_global_variables_max_connections'         # job mysqld
q 'node_memory_MemTotal_bytes'                     # job node
```

Targets `puzzbot` stay down until the bots are restarted with metrics enabled (section 2).
`mysqld` down + "Access denied" in `journalctl -u mysqld_exporter` means the MariaDB user (root block) was not created
or the password differs. If the error names `'exporter'@'127.0.0.1'` or a socket error, fix the `socket=` path in `.my.cnf` or add `host=127.0.0.1` and `CREATE USER`/`GRANT` for `'exporter'@'127.0.0.1'`.

## Rollback

```sh
sudo systemctl disable --now prometheus node_exporter mysqld_exporter
sudo rm -f /etc/systemd/system/{prometheus,node_exporter,mysqld_exporter}.service
sudo systemctl daemon-reload
sudo rm -rf /etc/prometheus /etc/mysqld_exporter /var/lib/prometheus
sudo rm -f /usr/local/bin/{prometheus,promtool,node_exporter,mysqld_exporter}
sudo userdel prometheus; sudo userdel node_exporter; sudo userdel mysqld_exporter
# MariaDB: DROP USER 'exporter'@'localhost';
```
Set `metrics.enabled` false in the bot configs (the bots are unaffected either way).

## Moving to Hetzner

Prometheus is self-contained: stop it, copy `/etc/prometheus` and `/var/lib/prometheus`
(the 90d history) to the new box, repeat section 1 there with the same pinned versions, repoint
the exporter at the new MariaDB, and update `metrics.prometheus_url` in the bot configs if
Prometheus is no longer on the same host.
