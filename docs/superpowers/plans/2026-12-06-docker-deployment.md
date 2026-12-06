# Docker Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a locally built Docker/Compose workflow for `catalog-capture-cli` on macOS/Linux ARM64 and x86_64 hosts, with persistent output, secure runtime credentials, and graceful stop behavior.

**Architecture:** A root multi-stage Dockerfile compiles the CLI and its pinned Nautilus path dependency for the current host architecture, then copies the binary into a minimal Linux runtime image. Compose builds that image locally and mounts operator config/data/secrets without putting secrets in image layers. The first iteration does not cross-build architectures or publish images from CI.

**Tech Stack:** Docker BuildKit/Dockerfile, Docker Compose v2, Rust/Cargo 1.100.1, Nautilus Trader sibling checkout pinned to the CI revision, shell and Markdown docs.

---

## Files and responsibilities

- Create `Dockerfile`: native multi-stage build, configurable Cargo venue features, runtime dependencies, non-root execution, direct CLI entrypoint.
- Create `.dockerignore`: prevent caches, generated output, credentials, and VCS metadata from entering the build context.
- Create `compose.yaml`: current-architecture build, one long-running capture service, config/data mounts, runtime env and optional metrics mapping, restart and stop grace period.
- Create `examples/docker/capture.toml.example`: minimal public-data daemon config with a container data path and metrics disabled.
- Create `docs/how_to/docker_capture.md`: host prerequisites, architecture scope, local build, validate/run/stop, credentials, storage, metrics, and limitations.
- Modify `docs/index.md` and `README.md`: expose the new runbook without changing the existing non-container quickstart.

## Task 1: Add safe Docker build context exclusions

**Files:**
- Create: `.dockerignore`

- [ ] **Step 1: Write exclusion rules for known local and sensitive content**

Add rules excluding `.git`, `.tools`, `target`, `bin`, `dist`, `data`, `logs`, `env`, `.env`, `.env.*`, `secrets`, private-key/certificate files, editor caches, Python caches, and generated docs output. Keep source, Cargo manifests/lockfile/config, scripts/bootstrap-deps.sh, and any required build metadata available.

- [ ] **Step 2: Check that required build inputs remain eligible**

Run `docker build --no-cache --progress=plain .` after Task 2 is in place. In the interim, review the ignore patterns against `Cargo.toml`, `Cargo.lock`, `.cargo/config.toml`, `rust-toolchain.toml`, `scripts/`, and `crates/` to ensure none are excluded.

- [ ] **Step 3: Commit**

```bash
git add .dockerignore
git commit -m "build: exclude local secrets and artifacts from Docker context"
```

## Task 2: Implement and build the multi-stage image natively

**Files:**
- Create: `Dockerfile`
- Reference: `rust-toolchain.toml`, `Cargo.toml`, `Makefile`, `scripts/bootstrap-deps.sh`, `.github/workflows/ci.yml`

- [ ] **Step 1: Define the build stage and preserve sibling dependency layout**

Use a pinned Rust 1.100.1 Linux build image with `build-essential`, `pkg-config`, `libssl-dev`, `curl`, `git`, and `clang` or the minimal proven subset. Copy the project into `/workspace/catalog_capture`, so Cargo's `../nautilus_trader_quantity_commission` path resolves at `/workspace/nautilus_trader_quantity_commission`. Run the repository bootstrap script with `--pin-ci` to clone/pin the Nautilus dependency at that sibling path. Keep this operation in the build stage only.

- [ ] **Step 2: Add configurable venue features with the existing capture default**

Declare a Docker build argument `CAPTURE_FEATURES` defaulting to `venue-binance,venue-deribit,venue-hyperliquid,venue-lighter`. Build with the pinned toolchain and lockfile:

```dockerfile
RUN ./scripts/cargo.sh +1.100.1 build --locked --release -p catalog-capture-cli \
    --no-default-features --features "${CAPTURE_FEATURES}"
```

Ensure Cargo.lock is copied and honored. Do not use all default features implicitly. Build args are not runtime switches, and documentation must explain that a config cannot activate an adapter omitted from the binary.

- [ ] **Step 3: Inspect runtime linkage before selecting the final image**

Build the release binary and inspect it with `ldd`. Select a runtime base compatible with the compiled glibc and required libraries. Install only runtime libraries actually required (for example, `libssl3`/CA certificates if linkage and TLS behavior require them). Do not assume the binary is fully static. Copy the binary into the runtime stage and verify `catalog-capture-cli --help` works there.

- [ ] **Step 4: Add runtime user, working paths, and direct entrypoint**

Create a non-root user and a stable work directory. Make the data directory writable by the runtime UID. Set `ENTRYPOINT ["/usr/local/bin/catalog-capture-cli"]` so runtime signals reach the Rust process directly. Do not bake config, catalog data, or credentials into the image.

- [ ] **Step 5: Build and smoke-test the image on the current host architecture**

Run:

```bash
docker build --progress=plain -t catalog-capture:local .
docker run --rm catalog-capture:local --help
```

Expected: build succeeds for the host architecture and help output identifies `catalog-capture-cli`. Record any discovered system packages in the Dockerfile and run `ldd` in the final image to ensure no missing shared libraries.

- [ ] **Step 6: Commit**

```bash
git add Dockerfile
git commit -m "build: add native multi-stage Docker image for capture CLI"
```

## Task 3: Add a safe, persistent Compose service and example config

**Files:**
- Create: `compose.yaml`
- Create: `examples/docker/capture.toml.example`

- [ ] **Step 1: Add a daemon-mode sample config**

Start from a simple public-data venue profile supported by the default build features. Set `capture_seconds = 0`, set `output.catalog_uri = "file:///data/catalog"`, and explicitly keep runtime metrics disabled. Ensure the example can pass `catalog-capture-cli validate` when mounted at `/config/capture.toml`.

- [ ] **Step 2: Define Compose build and service behavior**

Use the current directory as the build context, declare the Dockerfile, pass optional `${CAPTURE_FEATURES:-venue-binance,venue-deribit,venue-hyperliquid,venue-lighter}` as the build arg, and avoid a fixed `platform:` override. The service must run the CLI directly as `run --config /config/capture.toml`, mount the example/copied operator config read-only at that path, and mount a persistent host data directory at `/data`.

- [ ] **Step 3: Define safe runtime controls**

Set `init: true` only if needed for signal reaping without interposing on the CLI signal path; set `restart: on-failure`; configure `stop_signal: SIGTERM` and a grace period long enough for writer flush/sealing (initial value 60 seconds, confirm against project service guidance). Do not require privileged mode, host networking, or inbound ports by default.

- [ ] **Step 4: Document optional runtime secrets and metrics in Compose**

Allow runtime env-file injection from an ignored local file but do not require or copy it into the image. Document read-only mounts and environment path overrides for credential files such as Predict or Binance SBE. Keep metrics disabled in the sample. If an operator enables metrics, explain the in-container bind address and an explicit loopback-only host port mapping; avoid publishing a port by default.

- [ ] **Step 5: Validate Compose syntax and expansion**

Run `docker compose config` with only the sample config/data paths available. Expected: valid normalized configuration, no unresolved mandatory secret interpolation for public feeds, no `platform:` override, and correct mounts/command. Run `docker compose build` and then the CLI config validation command through the Compose image.

- [ ] **Step 6: Commit**

```bash
git add compose.yaml examples/docker/capture.toml.example
git commit -m "feat: add local Docker Compose capture service"
```

## Task 4: Verify data persistence, shutdown, and secret boundaries

**Files:**
- Test manually using: `Dockerfile`, `compose.yaml`, `examples/docker/capture.toml.example`

- [ ] **Step 1: Validate config through the image before capture**

Run:

```bash
docker compose run --rm capture validate --config /config/capture.toml
```

Expected: config validation succeeds for the selected venue feature set before any long-running process starts.

- [ ] **Step 2: Run a bounded smoke capture**

Create a temporary smoke config with a short capture duration and a data path under `/data`. Run the container, then verify Parquet/catalog output exists in the host-mounted data directory. Do not use a live infinite profile as the first smoke test.

- [ ] **Step 3: Verify daemon stop and sealing**

Start the daemon profile with `docker compose up -d`, confirm the CLI is the container's main process, then run `docker compose stop`. Expected: SIGTERM reaches the CLI, logs show normal capture completion, and the stop completes before the configured grace period. If it does not, fix the entrypoint/stop settings or adjust the timeout based on observed shutdown behavior.

- [ ] **Step 4: Verify persistence and recreation**

Confirm host catalog files survive `docker compose down` and container recreation. Never remove the host data directory as part of routine Compose cleanup.

- [ ] **Step 5: Check image and build context for secrets**

Use a dummy credential value only. Verify `.dockerignore` excludes local credential files; inspect `docker history --no-trunc catalog-capture:local` and the image filesystem to ensure no credential material or operator config was copied into layers. Confirm runtime env values are supplied only at container creation.

- [ ] **Step 6: Exercise optional metrics mapping if enabled**

Enable metrics only in a local test config, configure a container-reachable bind address, expose the port only on host loopback, and query `/metrics` and `/health`. Confirm metrics-off remains the default.

- [ ] **Step 7: Commit any validation-driven corrections**

```bash
git add Dockerfile compose.yaml .dockerignore examples/docker/capture.toml.example
git commit -m "fix: harden Docker capture runtime after smoke validation"
```

## Task 5: Document the operator workflow and link it

**Files:**
- Create: `docs/how_to/docker_capture.md`
- Modify: `docs/index.md`
- Modify: `README.md`

- [ ] **Step 1: Write the Docker how-to**

Document Docker Engine/Compose v2 on Linux and Docker Desktop on macOS; supported host OS/CPU matrix; requirement to build natively for each host architecture; explicit exclusion of cross-build, CI image publishing, and Kubernetes; config copy/edit; build/validate/up/logs/stop commands; persistent data mounts and Linux UID/GID ownership; runtime env and file secrets; metrics opt-in and port binding; outbound HTTPS/WSS; graceful shutdown; feature set fixed at image build time; existing tarball path unaffected.

- [ ] **Step 2: Add docs navigation**

Add a Docker capture row under the how-to table in `docs/index.md`.

- [ ] **Step 3: Add a concise README entry**

Link the new Docker runbook from the Cloud / unattended or documentation section. Preserve the existing native build and tarball workflows and state that Docker is an optional local-build deployment path.

- [ ] **Step 4: Run docs validation**

Run:

```bash
python3 scripts/check-docs.py
```

Expected: exit code 0 and no broken documentation links or schema errors. Also run `docker compose config` and the image validation command from the how-to to ensure copied commands are accurate.

- [ ] **Step 5: Commit documentation**

```bash
git add docs/how_to/docker_capture.md docs/index.md README.md
git commit -m "docs: add local Docker deployment guide"
```

## Task 6: Final acceptance on available host platforms

**Files:**
- No new files; acceptance verification of Docker assets and docs.

- [ ] **Step 1: Verify Linux ARM64 native build and smoke run**

On a Linux ARM64 host, run the Docker build, CLI `--help`, config validation, bounded capture, persistent-volume check, and graceful stop from Tasks 2-4.

- [ ] **Step 2: Verify Linux x86_64 native build and smoke run**

Repeat the same checks on a Linux x86_64 host.

- [ ] **Step 3: Verify macOS ARM64 and x86_64 Docker Desktop hosts**

On each available macOS architecture, build and run the native matching Linux container and repeat the CLI, config, persistence, and stop checks. Do not imply an architecture was verified if no machine was available.

- [ ] **Step 4: Run final repository checks**

Run `python3 scripts/check-docs.py`, `rtk git diff --check`, and `docker compose config`. Run `docker compose build` and bounded acceptance smoke tests on every available architecture.

- [ ] **Step 5: Record validation scope and commit final corrections**

Document exactly which host/architecture combinations were exercised and which remain unverified. Do not add CI image publishing or multi-arch manifests in this implementation. Commit any final change with a focused Conventional Commit message.
