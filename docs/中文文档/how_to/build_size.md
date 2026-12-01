# 构建缓存与磁盘占用

## 标准构建工具

本项目通过 `scripts/cargo.sh` 使用 [huacnlee/cargo](https://github.com/huacnlee/cargo)。其版本和 SHA-256 校验和固定在该脚本中。Make 目标、服务/打包脚本、pre-commit 钩子和 CI 都使用这个入口。该包装器在工作区根目录运行，并将其固定版本的二进制放在子进程 PATH 的最前面，包括外部 Cargo 子命令。自动更新已禁用；升级需要修改固定版本和校验和。

```bash
make install-cargo
make build
make test
# Direct Cargo commands:
./scripts/cargo.sh check -p catalog-capture-core --lib
```

Rust 1.100.1、rustfmt 和 Clippy 由 rustup 按照 `rust-toolchain.toml` 的规定提供。安装项目 Cargo 不会改变其他仓库的工具链。

## 磁盘空间的去向

| 位置 | 内容 |
|----------|----------|
| `.tools/cargo/<version>/cargo` | 固定版本的构建工具 |
| `target/` | 最终二进制和测试输出 |
| `~/.cargo/targets/<project>-<hash>/` | 项目中间产物和增量缓存，由其各个 worktree 共享 |
| `~/.cargo/targets/shared-deps/` | 跨项目共享的 registry/git 依赖构建产物 |
| `bin/catalog-capture-cli` | 用于部署的已安装产品二进制 |

设置了 `CARGO_HOME` 时，它会替换缓存路径中的 `~/.cargo`。本地 Nautilus 路径依赖仍会给项目构建带来庞大的 crate 依赖图。仅凭本地 `target/` 较小并不能说明构建的总磁盘占用。该分支版本会忽略 `--target-dir`、`CARGO_TARGET_DIR` 和构建目录配置；这些都无法隔离或迁移其缓存。

## 自动回收

唯一的缓存策略位于 `.cargo/config.toml`：

- 项目缓存使用自适应上限：最近一天内最大一次构建的两倍。
- 一天未使用的项目单元可被淘汰。
- 共享依赖的上限为 20 GiB，保留七天。
- 回收在构建之后运行，每小时最多一次。

这些是淘汰策略，而不是构建期间峰值磁盘占用的硬性上限。现有的 dev/test 配置禁用调试信息并保留增量编译；release 配置禁用增量编译。自动 GC 在保留有用的重建缓存的同时限制累积。

## 检查并回收空间

```bash
make cache-size   # local target plus all central Cargo caches
make clean        # this project's local and central build cache
```

请在本项目的构建/测试停止后再运行清理。执行 `make clean` 后，共享依赖仍可供其他项目使用。只删除 `target/` 不会回收中央中间产物。已部署的二进制保存在 `bin/` 中，它独立于可丢弃的构建缓存。

如果还必须删除全局共享依赖缓存，请先停止所有使用它的构建，然后只删除该目录：

```bash
rm -rf "${CARGO_HOME:-$HOME/.cargo}/targets/shared-deps"
```

下一次构建会重新编译共享依赖。本项目的清理不会清除同级的 Nautilus 构建树。

若要完全重置该分支版本的构建缓存，请停止**所有**使用该分支版本的仓库中的构建/测试，然后删除整个中央缓存以及本项目的本地输出：

```bash
make clean
rm -rf "${CARGO_HOME:-$HOME/.cargo}/targets"
```

这也会删除其他项目的中央构建缓存。它们是可丢弃的，会被重新构建；如果需要保留这些缓存，请使用上面范围更窄的清理方式。`target/` 同样是可丢弃的：删除它会删掉本地二进制和测试输出。这些目录中的临时构建/测试产物在验证后无需保留。请保留 `.tools/cargo/` 中的固定版本工具，以便下一次构建可以运行。

中央目录是 **`~/.cargo/targets/`**（复数形式）。不要为了清理构建输出而删除整个 `~/.cargo/` 目录：其中还包含已安装的工具、配置，以及可能存在的 registry 凭据。其中的 `registry/` 和 `git/` 目录缓存的是依赖源码，而不是构建输出；删除它们需要重新下载依赖，并会影响离线构建。

## 更小的产品构建

只编译录制服务所需的交易场所：

```bash
# Standard Binance + Deribit + Hyperliquid + Lighter graph:
make build-release-capture
# Single-venue development:
make build-slim FEATURES=venue-deribit
# Smaller final binary, with slower linking:
make build-release-small
```

这些 release 目标会安装 `bin/catalog-capture-cli`。请从这个已安装的二进制运行录制服务，这样构建缓存回收就不会影响已部署的可执行文件。除非确有需要，否则不要在仅用于录制的服务器上运行完整的 Nautilus 工作区测试、nextest 归档或 API 文档构建。
