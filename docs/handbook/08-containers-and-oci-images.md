# Chapter 8 — Containers and OCI images

**Learning objectives.** Explain what a container and an OCI image are; read the connector's rock definition and
Dockerfile; build the image; run it standalone; and explain the security choices in both.

**Key terms:** container, namespace, cgroup, image, layer, registry, tag, digest, OCI, Dockerfile, multi-stage
build, rock, rockcraft, Pebble entrypoint, non-root user, read-only root filesystem.

---

## 8.1 Container in one paragraph

A container is an ordinary Linux process that the kernel isolates: it sees its own filesystem (from an **image**),
its own process tree and network (namespaces), and is limited in CPU and memory (cgroups). It is not a VM: there is
one kernel, the host's. An **OCI image** is the standard packaging of that filesystem plus metadata (entrypoint,
user, environment), stored as layers in a **registry** and identified by a **digest** (a hash of its content). A
**tag** (`0.1.0`) is a movable name for a digest.

## 8.2 Two ways this project builds an image

| | Rock (`containers/rockcraft.yaml`) | Dockerfile (`containers/Dockerfile`) |
|---|---|---|
| Tool | `rockcraft pack` | `docker build` / `podman build` |
| Base | Ubuntu 24.04 packages, chiselled by rockcraft | `ubuntu:24.04` image |
| Entrypoint | Pebble (service `smo-observability` declared in the file) | `smo-observability run ...` |
| Used by | the charm (`connector-image` resource on Charmhub) | plain Kubernetes, Docker, Podman |
| User | `_daemon_` (uid 584792) | same uid, created in the Dockerfile |

The rock is preferred under Juju because every charmed workload container runs Pebble, and a rock already has it.

## 8.3 The rock, line by line

```yaml
name: smo-observability
base: ubuntu@24.04
version: "0.1.0"
run-user: _daemon_            # uid/gid 584792, non-root
services:
  smo-observability:
    override: replace
    startup: enabled
    command: smo-observability run --config /etc/smo-observability/config.yaml
    kill-delay: 20s
parts:
  connector:
    plugin: python
    source: ..
    python-requirements: [requirements.lock]      # exact pins with sha256 hashes: pip checks them
    stage-packages: [python3-venv, ca-certificates]
```

`parts` say how to build: the Python plugin creates a virtual environment, installs the locked dependencies, then
the connector. `ca-certificates` gives the system trust store (used when no `ca_file` is set). The release workflow
checks that `version` here equals the version in `pyproject.toml`.

## 8.4 The Dockerfile: multi-stage and non-root

Stage one installs Python, creates `/opt/venv`, installs `requirements.lock` with `--require-hashes`, then the
connector. Stage two starts again from a clean `ubuntu:24.04`, installs only `python3` and `ca-certificates`,
creates the `_daemon_` user, copies `/opt/venv` from stage one and switches to `USER 584792`. Build tools never reach
the final image. A `HEALTHCHECK` calls `/healthz`.

## 8.5 Building

```bash
# rock (needs LXD, or run on Ubuntu 24.04 with --destructive-mode as CI does)
cd containers && rockcraft pack
# OCI with Docker
docker build -f containers/Dockerfile -t smo-observability:0.1.0 .
```

The rock has been built by the release workflow on GitHub Actions (Ubuntu 24.04 runner, `--destructive-mode`) for
every Charmhub release since 2026-12-13; the latest run released charm revision 4 with image resource revision 3.
The Docker build has not been run yet.

## 8.6 Running standalone

```bash
docker run --rm -p 8080:8080 \
  -v $PWD/config.yaml:/etc/smo-observability/config.yaml:ro \
  -v $PWD/secrets:/etc/smo-observability/secrets:ro \
  smo-observability:0.1.0
curl -s localhost:8080/metrics | head
```

The configuration points at `/etc/smo-observability/secrets/token`; the secret is mounted read-only and never
baked into the image.

## 8.7 Security checklist for the image

- Non-root user, no shell login (`/usr/sbin/nologin`), no build tools in the final image.
- Dependencies pinned by hash; SBOM in `sbom/`.
- No secrets in layers (check with `docker history --no-trunc`).
- In Kubernetes: `runAsNonRoot`, `allowPrivilegeEscalation: false`, `seccompProfile: RuntimeDefault`
  (`deployment/kubernetes/40-deployment.yaml`).

## 8.8 Exercises

1. Build the Docker image and run `docker run --rm smo-observability:0.1.0 --version`.
2. Run `id` inside the container. Which uid do you get, and where is it set?
3. Why is `stage-packages: [ca-certificates]` needed even though the connector verifies against `ca_file`?

## 8.9 Summary

The connector ships as a rock for Juju and as a multi-stage Docker image for everything else; both run as a
non-root user, install only hashed dependencies and keep secrets outside the image.
