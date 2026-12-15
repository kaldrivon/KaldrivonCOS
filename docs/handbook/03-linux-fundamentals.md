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

## 3.2 Users, sudo and permissions

```bash
id                                         # your user and groups
sudo snap install k8s --classic            # run one command as root
ls -l /etc/smo-observability/secrets/token # -rw------- 1 _daemon_ _daemon_ ...
chmod 600 secrets/token                    # owner read/write only
```

`-rw-------` reads as: file, owner may read and write, group nothing, others nothing. The connector's secrets are
always 0600 and owned by the service user; configuration files 0640. Run the connector as a normal user, never as
root (the rock uses `_daemon_`, uid 584792).

## 3.3 Processes, signals, services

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

## 3.4 Packages: apt and snap

```bash
sudo apt update && sudo apt install -y git python3-venv
snap info k8s                            # channels available
sudo snap install juju --channel=3.6/stable
snap list                                # installed snaps and their channels
sudo snap refresh juju                   # update now
```

A snap **channel** is `track/risk` (`3.6/stable`). Pin the track in production so a major version never arrives
by itself.

## 3.5 Networking checks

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

## 3.6 TLS checks with openssl

```bash
openssl s_client -connect smo:8770 -servername smo </dev/null 2>/dev/null | openssl x509 -noout \
        -subject -issuer -dates -ext subjectAltName -fingerprint -sha256
openssl x509 -in northbound.crt -noout -fingerprint -sha256
```

The second line is how the MiniSMO certificate fingerprint was checked against the connector's
`fetch-certificate` output (chapter 21).

## 3.7 Environment variables and proxies

```bash
export NO_PROXY=127.0.0.1,localhost,192.0.2.2
env | grep -i proxy
```

Corporate and sandbox proxies intercept HTTPS unless the destination is in `NO_PROXY`. A PM file fetch from an
address not in `NO_PROXY` failed in the development sandbox for exactly that reason (TEST-REPORT L26).

## 3.8 Reading logs

The connector logs JSON, one object per line; `jq` makes it readable:

```bash
smo-observability run --config config.yaml | jq -c 'select(.event | startswith("alarm."))'
```

## 3.9 Exercises

1. Find which process listens on port 8080 in the lab VM.
2. Show the SHA-256 fingerprint of any public website's certificate with `openssl s_client`.
3. Why does `kill -9` on the connector leave a subscription on the SMO, and how does the connector recover?

## 3.10 Summary

Shell, permissions, processes, packages, network layers, TLS and logs: with these commands you can install the
lab, check every link between the connector and an SMO, and read what the connector says.
