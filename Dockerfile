# syntax=docker/dockerfile:1.7

ARG RUST_VERSION=1.100.1

FROM rust:${RUST_VERSION}-slim-bookworm AS builder

ARG CAPTURE_FEATURES=venue-binance,venue-deribit,venue-hyperliquid,venue-lighter
ARG CARGO_BUILD_JOBS=2
ARG RUST_VERSION

ENV DEBIAN_FRONTEND=noninteractive \
    CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS} \
    CARGO_BUILD_GC_ENABLED=false \
    CARGO_FORK_AUTO_UPDATE=0

RUN apt-get update && apt-get install --no-install-recommends -y \
      build-essential \
      ca-certificates \
      clang \
      curl \
      git \
      libssl-dev \
      lld \
      pkg-config \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace/catalog_capture

# Cargo.toml has path dependencies at ../nautilus_trader_quantity_commission.
# bootstrap-deps preserves that sibling layout and pins the Nautilus revision
# used by CI. The sibling checkout exists only in this disposable build stage.
COPY . .
RUN ./scripts/bootstrap-deps.sh --pin-ci --skip-verify

# Use the project's checksum-pinned Cargo wrapper, as `make build-release-capture`
# does. The lockfile is updated/resolved by the repository's normal build flow;
# do not add --locked here because the CI-pinned Nautilus path dependency can
# differ from the developer's sibling checkout used to create Cargo.lock.
RUN ./scripts/cargo.sh --install \
    && ./scripts/cargo.sh +${RUST_VERSION} build --release \
      -p catalog-capture-cli \
      --no-default-features \
      --features "${CAPTURE_FEATURES}"

RUN install -D -m 0755 target/release/catalog-capture-cli /out/catalog-capture-cli

FROM debian:bookworm-slim AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    NAUTILUS_LOG=stdout=Info\;is_colored=false

RUN apt-get update && apt-get install --no-install-recommends -y \
      ca-certificates \
      libgcc-s1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 capture \
    && useradd --system --uid 10001 --gid capture --home-dir /nonexistent \
      --no-create-home --shell /usr/sbin/nologin capture \
    && mkdir -p /data /config \
    && chown capture:capture /data /config

COPY --from=builder /out/catalog-capture-cli /usr/local/bin/catalog-capture-cli

WORKDIR /
USER 10001:10001

ENTRYPOINT ["/usr/local/bin/catalog-capture-cli"]
