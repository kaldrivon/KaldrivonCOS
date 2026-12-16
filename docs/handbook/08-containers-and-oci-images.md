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
every Charmhub release since 2026-12-13. On 2026-12-16 the workflow released charm revision 12 with image resource
revision 11. One run that day failed at the very last step, the upload to Charmhub ("Remote end closed connection
without response"); the same workflow, run again unchanged, succeeded. Network errors at an upload are worth one
retry before you look for a bug. The Docker build has not been run yet.

## 8.6 How the image reaches the cluster

```text
GitHub Actions: charmcraft pack -> .charm file -> charmcraft upload ---------------------------> charm revision 12
                rockcraft pack  -> .rock file  -> skopeo copy into the local Docker daemon
                                               -> charmcraft upload-resource --image ----------> resource connector-image r11
charmcraft release ... --revision=12 --resource=connector-image:11 --channel=latest/edge
```

The charm and its image are versioned separately on Charmhub: revision numbers count uploads of each, so charm
revision 12 travels with image revision 11. A release ties one charm revision to one image revision in a channel.
`juju deploy` or `juju refresh` then fetches both; Juju hands the image reference to Kubernetes, and the node's
container runtime (containerd) pulls the layers from Charmhub's registry. You never run `docker pull` yourself.

To see which image a pod runs:

```bash
sudo k8s kubectl -n smo get pod kaldrivon-smo-observability-k8s-0 -o jsonpath='{.spec.containers[*].image}'
```

It prints one image per container: Juju's own image for the `charm` container and the Charmhub reference of
`connector-image` for `connector`. A reference ending in `@sha256:...` names an exact **digest**: the content cannot
change under that name, which is why charms pin images by digest rather than by tag.

## 8.7 Running standalone

```bash
docker run --rm -p 8080:8080 \
  -v $PWD/config.yaml:/etc/smo-observability/config.yaml:ro \
  -v $PWD/secrets:/etc/smo-observability/secrets:ro \
  smo-observability:0.1.0
curl -s localhost:8080/metrics | head
```

The configuration points at `/etc/smo-observability/secrets/token`; the secret is mounted read-only and never
baked into the image.

## 8.8 Two processes, one image: Pebble and the connector

Inside the `connector` container there are two programs: Pebble (process 1, mounted there by Juju) and the connector
(started by Pebble as `_daemon_`). Both read the same filesystem from the image. That mattered in the lab: Pebble
pushes the logs to Loki, and Pebble (a Go program) trusts the certificate authorities found in the image's
`/etc/ssl/certs`, the folder `ca-certificates` fills. When COS's Loki address was signed by a private CA, the fix was
to add that CA to this folder from the charm (chapter 17). The connector itself does not use that folder for
MiniSMO: it verifies MiniSMO against the certificate stored by `trust-producer-certificate` (chapter 21).

## 8.9 Security checklist for the image

- Non-root user, no shell login (`/usr/sbin/nologin`), no build tools in the final image.
- Dependencies pinned by hash; SBOM in `sbom/`.
- No secrets in layers (check with `docker history --no-trunc`).
- In Kubernetes: `runAsNonRoot`, `allowPrivilegeEscalation: false`, `seccompProfile: RuntimeDefault`
  (`deployment/kubernetes/40-deployment.yaml`).

## 8.10 Exercises

1. Build the Docker image and run `docker run --rm smo-observability:0.1.0 --version`.
2. Run `id` inside the container. Which uid do you get, and where is it set?
3. Why is `stage-packages: [ca-certificates]` needed even though the connector verifies against `ca_file`?
4. Charm revision 12 and image revision 11 were released together. Why are the numbers different?
5. Where does the image the lab pod runs come from, and who pulls it?

Answers: 2. 584792, set by `run-user: _daemon_` in the rock and `USER 584792` in the Dockerfile. 3. `ca_file` is
optional (without it the connector uses the system store), and other programs in the container, Pebble's log
forwarding in particular, only know the system store. 4. Charmhub counts uploads of the charm and of each resource
separately; some uploads of one did not change the other. 5. From Charmhub's registry as the `connector-image`
resource; the node's container runtime pulls it when Juju creates the pod.

## 8.11 Summary

The connector ships as a rock for Juju and as a multi-stage Docker image for everything else; both run as a
non-root user, install only hashed dependencies and keep secrets outside the image.
