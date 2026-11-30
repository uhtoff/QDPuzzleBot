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
# Plesk's Monitoring extension (Grafana + its own collector) may already be installed
plesk bin extension --list 2>/dev/null | grep -i -E 'monitoring|grafana' || echo "no Plesk monitoring ext listed"
ss -ltnp 2>/dev/null | grep -i -E 'grafana|prometheus|node_exporter' || true
systemctl list-units --all 2>/dev/null | grep -i -E 'grafana|sw-collectd|prometheus|node_exporter' || true
```

If anything already holds 9090/9100/9104, stop and pick other ports (edit the unit files,
`prometheus.yml`, and `metrics.prometheus_url` in the bot configs). Prometheus wants
roughly 300-500 MB RAM at this scale; check `free -m` has room.

## 1. MariaDB exporter password

Pick a password and keep it in your shell for steps 2 and 3 (do not put it on a command line
that lands in shared history; `read -rs` is safe):

```sh
read -rs EXPORTER_PW; export EXPORTER_PW
```

## 2. Root install block

Run from the repo checkout that contains `ops/monitoring/` (e.g. the staging checkout, or
scp the six files over). Idempotent: safe to re-run. Services start only if `promtool check
config` passes.

```sh
cd /path/to/puzzbot   # the checkout containing ops/monitoring
sudo EXPORTER_PW="$EXPORTER_PW" REPO="$PWD" sh <<'EOS'
set -eu
P=3.16.0; N=1.13.1; M=0.21.0
W=$(mktemp -d); cd "$W"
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

install -d -m 0750 -o mysqld_exporter -g mysqld_exporter /etc/mysqld_exporter
umask 077
printf '[client]\nuser=exporter\npassword=%s\nhost=localhost\n' "$EXPORTER_PW" > /etc/mysqld_exporter/.my.cnf
chown mysqld_exporter:mysqld_exporter /etc/mysqld_exporter/.my.cnf
chmod 0600 /etc/mysqld_exporter/.my.cnf
umask 022

for s in prometheus node_exporter mysqld_exporter; do
  install -m 0644 "$REPO/ops/monitoring/$s.service" /etc/systemd/system/$s.service
done
systemctl daemon-reload
promtool check config /etc/prometheus/prometheus.yml \
  && systemctl enable --now node_exporter mysqld_exporter prometheus
EOS
```

## 3. MariaDB grants

`mysqld_exporter.sql` creates the `exporter` user (3 connection cap; `PROCESS`,
`BINLOG MONITOR`, `SLAVE MONITOR` on `*.*`, `SELECT` on `performance_schema.*`; nothing on
puzzbot schemas). It works on MariaDB 10.11 (>=10.5 syntax; MySQL 8 would use
`REPLICATION CLIENT`, not relevant here). Substitute the password and apply as the DB admin:

```sh
sed "s/CHANGE_ME/$EXPORTER_PW/g" ops/monitoring/mysqld_exporter.sql | mysql -uadmin -p"$(sudo cat /etc/psa/.psa.shadow)"
sudo systemctl restart mysqld_exporter
```

(Password containing `'` or `/` breaks the sed; pick an alphanumeric one.)

## 4. Per-bot config.json

Add to each bot's `config.json` (keys are optional; defaults are off):

Live bot:
```json
"metrics": {"enabled": true, "port": 9101, "instance": "live"},
"web": {"root_user_ids": ["<Uhtoff's Discord user id>"]}
```
Test bot: same but `"port": 9102, "instance": "test"`.

Merge `root_user_ids` into the existing `web` object if one exists. To copy the id: Discord
Settings -> Advanced -> Developer Mode on, then right-click the user -> Copy User ID.
Then restart each bot (a push does this; for test use `systemctl --user restart puzzbot`).

## 5. Verify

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

Targets `puzzbot` stay down until the bots are restarted with metrics enabled (step 4).
`mysqld` down + "Access denied" in `journalctl -u mysqld_exporter` means step 3 is missing
or the passwords differ.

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
(the 90d history) to the new box, repeat step 2 there with the same pinned versions, repoint
the exporter at the new MariaDB, and update `metrics.prometheus_url` in the bot configs if
Prometheus is no longer on the same host.
