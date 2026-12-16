# Chapter 3 — Linux fundamentals required for this project

**Learning objectives.** Work comfortably in an Ubuntu shell: files and permissions, users, processes and
services, packages and snaps, networking checks, TLS checks, and reading logs; all with the commands this project
actually uses.

**Key terms:** shell, path, home directory, permission bits, owner, sudo, process, signal, systemd unit, snap,
apt, IP address, port, DNS, `curl`, `openssl`, journal.

---

## 3.1 The shell and paths

```bash
pwd                       # where am I
ls -la                    # list, including hidden files, with permissions
cd ~/KaldrivonCOS         # ~ is your home directory
cat docs/LAB-QUICKSTART.md | less        # read a file page by page (q to quit)
grep -rn "smo-url" docs/                 # search text recursively, with line numbers
```

Absolute paths start with `/` (`/etc/smo-observability/config.yaml`); relative paths start from where you are.

## 3.2 Pipes, redirection and quoting

Most lab commands chain small tools with `|` (send the output of one command into the next):

```bash
juju debug-log --include kaldrivon-smo-observability-k8s/0 --replay | grep -i receive-ca-cert | tail -3
```

reads: print the whole debug log, keep only lines containing "receive-ca-cert" (any case, `-i`), show the last three.
The other symbols you will meet:

| Symbol | Meaning | Example |
|---|---|---|
| `>` | write output to a file (replace it) | `juju status > status.txt` |
| `>>` | append | `echo done >> notes.txt` |
| `2>&1` | send errors where the normal output goes | `cmd > all.txt 2>&1` |
| `</dev/null` | give the command an empty input | `openssl s_client ... </dev/null` (stops it waiting) |
| `$(...)` | replace by the output of a command | `-H "Authorization: Bearer $(cat token)"` |
| `&&` / `\|\|` | run the next only if the first succeeded / failed | `have k8s \|\| sudo snap install k8s --classic` |
| `\` at line end | the command continues on the next line | long `curl` commands |

**Quoting** decides what the shell changes before a program sees its arguments. Inside `'single quotes'` nothing is
changed; inside `"double quotes"` variables (`$HOME`) and `$(...)` are expanded but spaces stay in one argument.
Commands passed through to another machine are interpreted twice, once locally and once there. In the lab, this
failed:

```text
juju ssh --container connector kaldrivon-smo-observability-k8s/0 python3 -c "import urllib.request;print('\n'.join(...))"
sh: 1: Syntax error: word unexpected (expecting ")")
```

because the local shell removed the double quotes and the remote shell then saw bare brackets. The fix is to quote the
whole remote command once, `"python3 -c '...'"`, and do the filtering locally with `| grep` (chapter 11, section
"Hooks and the debug log").

## 3.3 Users, sudo and permissions

```bash
id                                         # your user and groups
sudo snap install k8s --classic            # run one command as root
ls -l /etc/smo-observability/secrets/token # -rw------- 1 _daemon_ _daemon_ ...
chmod 600 secrets/token                    # owner read/write only
```

`-rw-------` reads as: file, owner may read and write, group nothing, others nothing. The connector's secrets are
always 0600 and owned by the service user; configuration files 0640. Run the connector as a normal user, never as
root (the rock uses `_daemon_`, uid 584792).

## 3.4 Processes, signals, services

```bash
ps aux | grep smo-observability         # running processes
kill -TERM <pid>                        # ask a process to stop cleanly
systemctl status snapd                  # a systemd service
journalctl -u snapd -n 50               # its last 50 log lines
```

SIGTERM is a polite request; the connector uses it to delete its own subscription and give up leadership before
exiting. SIGKILL (`kill -9`) cannot be caught: the process dies immediately, and a subscription can be left behind
(the connector cleans that up at its next start using `state_dir`). Inside Kubernetes the same happens through
Pebble's `kill-delay` (chapter 13).

## 3.5 Packages: apt and snap

```bash
sudo apt update && sudo apt install -y git python3-venv
snap info k8s                            # channels available
sudo snap install juju --channel=3.6/stable
snap list                                # installed snaps and their channels
sudo snap refresh juju                   # update now
```

A snap **channel** is `track/risk` (`3.6/stable`). Pin the track in production so a major version never arrives
by itself.

## 3.6 Snap confinement: the `/tmp` lesson

Snaps run confined: a snap sees only the parts of the system it is allowed to. Each snap gets its own private `/tmp`,
and strictly confined snaps such as `juju` cannot read hidden files (names starting with a dot) in your home. In the
lab, a token written to `/tmp/token` and handed to `juju add-secret ... token#file=/tmp/token` failed with "no such
file": the file existed for the shell, not for Juju. The install script now writes the token to a normal file in
`$HOME`, readable only by you (`chmod 600`), and deletes it right after. Classic snaps (`k8s`, `terraform`, installed
with `--classic`) are not confined this way.

## 3.7 Disk, memory and time

```bash
df -h /                  # free disk space on the root filesystem
du -sh ~/cos             # size of one folder
free -g                  # memory in GB; "available" is what matters
uptime                   # load averages and how long since boot
date; date -u            # local time and UTC
timedatectl              # time zone and whether the clock is synchronised
```

COS Lite needs about 8 GB of memory and fills a small disk with Prometheus and Loki data; `free -g` and `df -h` are the
first checks when pods stay `Pending` (chapter 9).

Logs are in **UTC** (the `Z` or `+00:00` at the end of a timestamp). In the lab, Pebble's line
`2026-12-15T22:19:31.479Z ... streaming.ready` meant 17:19 in Toronto (UTC-5): two minutes before the check that
seemed to show a missing stream. Converting log times to local time before drawing conclusions saved a wrong
diagnosis (chapter 24, case 3).

## 3.8 Networking checks

```bash
ip -4 addr                                # your addresses
hostname -I                               # the short version
ss -ltnp                                  # which ports are listening, by which process
nc -zv 192.168.1.50 8770                  # can I open TCP to the SMO?
curl -sS https://smo:8770/3GPPManagement/FaultSupervisionMnS/v1800/alarms/alarmCount \
     -H "Authorization: Bearer $(cat token)" --cacert smo-ca.pem
```

Work from the bottom up: address, route, TCP (`nc`), TLS (`openssl`, below), HTTP (`curl`). The connector's
statuses follow the same layers: `unreachable` (TCP), `tls_error` (TLS), `unauthorized` (HTTP 401/403),
`not_offered` (404), `invalid` (wrong content).

Never use `curl -k` (`--insecure`) on a production token: it sends the token to whoever answers.

## 3.9 TLS checks with openssl

```bash
openssl s_client -connect smo:8770 -servername smo </dev/null 2>/dev/null | openssl x509 -noout \
        -subject -issuer -dates -ext subjectAltName -fingerprint -sha256
openssl x509 -in northbound.crt -noout -fingerprint -sha256
```

The second line is how the MiniSMO certificate fingerprint was checked against the connector's
`fetch-certificate` output (chapter 21).

## 3.10 Environment variables and proxies

```bash
export NO_PROXY=127.0.0.1,localhost,192.0.2.2
env | grep -i proxy
```

Corporate and sandbox proxies intercept HTTPS unless the destination is in `NO_PROXY`. A PM file fetch from an
address not in `NO_PROXY` failed in the development sandbox for exactly that reason (TEST-REPORT L26).

## 3.11 Reading logs

The connector logs JSON, one object per line; `jq` makes it readable:

```bash
smo-observability run --config config.yaml | jq -c 'select(.event | startswith("alarm."))'
```

## 3.12 Reading a shell script: `install-lab.sh`

The lab script is ordinary Bash. Five patterns explain most of it:

```bash
set -euo pipefail                      # stop at the first error, on unset variables, and on failures inside pipes
have() { command -v "$1" >/dev/null 2>&1; }      # a function: is this program installed?
have juju || sudo snap install juju --channel="$JUJU_CHANNEL"    # install only if missing
JUJU_CHANNEL=${JUJU_CHANNEL:-3.6/stable}          # default value unless the caller set one
cat > "$HOME/cos/main.tf" <<'TF'                  # a "here document": the lines up to the marker become the file
...
TF
```

Checking before acting (`have`, `juju models | grep -q`, `kc get svc`) is what makes the script **idempotent**: you can
run it again after any failure and it continues where it stopped. `bash -n install-lab.sh` checks the syntax without
running anything; `bash -x install-lab.sh` prints every command as it runs, which is the quickest way to see where a
script goes wrong. A here document ends at the first line that is exactly its marker, so text containing that marker
ends it early: a mistake made while writing this very chapter.

## 3.13 Multipass, from the Windows side

The Windows lab runs Ubuntu in a Multipass VM. The commands used there, in PowerShell:

```powershell
multipass launch 24.04 --name cos-lab --cpus 4 --memory 10G --disk 60G
multipass shell cos-lab                                   # a shell inside the VM (uses SSH)
multipass transfer .\install-lab.sh cos-lab:/home/ubuntu/install-lab.sh
multipass transfer cos-lab:/home/ubuntu/cos-lab-ca.pem $HOME\Downloads\
multipass exec cos-lab -- sudo k8s status                 # one command, no interactive shell
multipass stop cos-lab; multipass set local.cos-lab.memory=16G; multipass start cos-lab
multipass delete cos-lab; multipass purge
```

`multipass shell` is SSH under the hood, which is why the lab's load-balancer mistake (chapter 10) showed up as
"ssh connection failed: Timeout connecting to 10.97.0.235", and why `Test-NetConnection <ip> -Port 22` was the right
test.

## 3.14 Exercises

1. Find which process listens on port 8080 in the lab VM.
2. Show the SHA-256 fingerprint of any public website's certificate with `openssl s_client`.
3. Why does `kill -9` on the connector leave a subscription on the SMO, and how does the connector recover?
4. Write one command that shows the last five lines of the lab's debug log that mention "hook failed".
5. A token file is at `/tmp/t`. Why can `cat /tmp/t` work while `juju add-secret s token#file=/tmp/t` fails?
6. Convert the log time `2026-12-16T15:05:41Z` to Toronto time in December.

Answers: 1. `sudo ss -ltnp | grep 8080` finds nothing in the lab VM: the connector listens inside its pod; ask
Kubernetes instead (`sudo k8s kubectl -n smo get pod -o wide`). 3. SIGKILL cannot be caught, so the
delete-subscription code never runs; at the next start the connector reads the saved subscription id from
`state_dir` and deletes that orphan first. 4. `juju debug-log --replay | grep -i "hook failed" | tail -5`. 5. The juju
snap has its own private `/tmp`. 6. 10:05:41 (UTC-5).

## 3.15 Summary

Shell, permissions, processes, packages, network layers, TLS and logs: with these commands you can install the
lab, check every link between the connector and an SMO, and read what the connector says.
