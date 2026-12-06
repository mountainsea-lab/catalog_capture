# Docker Deployment Design: Local macOS and Linux Builds

Date: 2026-12-06

## Status and scope

Approved design for a first local-validation iteration. Add Dockerfile and Docker Compose support for running `catalog-capture-cli` on macOS and Linux hosts with ARM64 (`aarch64`) or x86_64 (`amd64`) CPUs. The host runs a native build of a Linux container image for its own architecture. macOS requires Docker Desktop or another Linux-container runtime.

This scope does not include cross-architecture builds, publishing images, CI workflows, Kubernetes/Helm, or replacing the existing tarball-based cloud package. A native multi-platform manifest may be considered after local validation.

## Existing project constraints

- The product entrypoint is the Rust binary `catalog-capture-cli`; capture runs with `run --config <path>` and configurations can be checked with `validate --config <path>`.
- Cargo dependencies include a sibling path dependency at `../nautilus_trader_quantity_commission`. `scripts/bootstrap-deps.sh` can provision this checkout and pin the CI revision. Docker build context and dependency bootstrap must preserve that expected sibling path.
- `scripts/package-cloud.sh` deliberately builds only for the build host and creates a tarball, not an OCI image.
- Output defaults to `file://./data/catalog`; persistent catalog storage therefore needs a host bind mount or named volume. The config path and catalog URI must be compatible with the container working directory.
- Runtime `capture_seconds = 0` is daemon mode and exits gracefully on SIGTERM. Credentials are supported via environment or dedicated credential files. Metrics are optional and disabled by default.

## Proposed components

1. **Root Dockerfile, multi-stage**
   - Build stage uses a pinned Rust toolchain and installs the system build prerequisites required by this workspace.
   - It prepares the Nautilus sibling path dependency using the CI-pinned revision, then builds the single CLI binary in release mode.
   - Venue features are configurable at image build time, with a documented default capture feature set matching `make build-release-capture`.
   - Runtime stage contains the binary and only its required runtime libraries, uses a non-root user, sets a stable working directory, and starts the CLI directly (no shell wrapper) so Docker stop signals reach it.
   - Exact base image and OS package list will be validated against the actual build on both target architectures before implementation is declared complete.

2. **Root Compose file**
   - Builds locally for the current host architecture by default; no `platform:` override that silently emulates a different CPU.
   - Runs one capture process with a required mounted TOML config, persistent catalog data, restart-on-failure behavior, and a graceful stop timeout.
   - Supports optional env-file/environment credential injection without putting secrets in the image or versioned config. Document read-only credential-file mounts for feeds that require them.
   - Metrics remain opt-in. If enabled, expose the configured port and bind address; default host exposure should be loopback-only unless the operator deliberately changes it.

3. **Ignore and operator documentation**
   - Add `.dockerignore` to exclude build outputs, catalogs, logs, local credentials, git data, and unrelated files from build context.
   - Add a Docker how-to that documents prerequisites, config placement, feature selection, build/run/validate commands, volume ownership, credential handling, metrics, graceful shutdown, and limitations.
   - Link the how-to from the README and/or docs index without changing the existing non-container deployment workflow.

## Operator workflow

The intended local workflow is:

1. Copy or create a TOML config outside the image build context's secret-bearing paths; set `capture_seconds = 0` and a catalog URI whose container path maps to the persistent data mount.
2. Build the image on the target host architecture with Docker Compose, optionally choosing the venue feature list.
3. Validate the mounted configuration using the image's CLI before beginning a long capture.
4. Start the service with Compose and verify logs, mounted catalog output, and optional health/metrics endpoints.
5. Stop with Compose; Docker sends SIGTERM and waits for the configured grace period so the recorder can flush/seal files.

The exact commands and example configuration will be settled during implementation and tested rather than assumed here.

## Data flow and security

The host supplies capture TOML and optional secrets. The container validates the configuration, connects outbound to venue APIs over HTTPS/WSS, and writes catalog files to a persistent mount. No inbound application port is required unless metrics are enabled. Credentials must be injected at runtime, never baked into image layers or copied into the image build context. The container should not require privileged mode or host networking.

## Compatibility and limitations

- Supported host/CPU combinations: macOS ARM64, macOS x86_64, Linux ARM64, Linux x86_64, provided a compatible Docker runtime is installed. The image itself is Linux.
- Initial implementation validates native local builds on the available machines; support claims for both architectures require actual build/run validation on each architecture or suitable native CI runners in a later phase.
- Cross-building via QEMU/Buildx is explicitly out of scope for the first iteration.
- Venue features excluded from the image cannot be enabled by TOML at runtime; build feature selection must match the capture profile.
- Catalog persistence, sufficient disk space, outbound venue connectivity, credential provisioning, and runtime shared-library compatibility remain operator responsibilities documented by the project.

## Validation criteria

- Docker build succeeds natively on ARM64 and x86_64 Linux; macOS hosts can build/run the corresponding Linux image using Docker Desktop.
- Container CLI can execute `--help` and `validate --config` for a representative public-data profile.
- Compose starts a daemon capture, writes catalog output to a persistent host mount, and preserves it across container recreation.
- SIGTERM/Compose stop reaches the CLI and allows a normal graceful completion within the configured timeout.
- Optional credentials are not present in image layers, and no secrets are included in the build context.
- Optional metrics can be enabled and reached through the documented port mapping; default config remains metrics-off.
- Documentation distinguishes native per-host builds from multi-architecture image publishing and documents all required operator inputs.

## Risks and decisions deferred

- Nautilus's pinned path dependency may need additional Git/submodule tooling or OS packages in the build stage; resolve from observed build errors, not by broadening the runtime image prematurely.
- Native runtime linkage must be inspected to select the runtime base safely.
- Runtime UID/GID ownership of bind-mounted catalog directories differs across Docker Desktop and Linux; provide a clear setup option without requiring privileged containers.
- CI image publishing and multi-architecture manifests are deliberately deferred until the user has locally validated the basic setup.
