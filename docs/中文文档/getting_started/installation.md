# 安装

## 目录结构

路径依赖需要 Nautilus Trader 仓库位于同级目录：

```text
~/work/nautilus_trader_quantity_commission   # 适配器 + 持久化
~/work/catalog_capture   # 本仓库
```

## 初始化

```bash
make bootstrap-deps          # 推荐：解析同级仓库 + 检出 CI 固定版本
# make bootstrap-deps-local  # 仅解析同级仓库（不检出固定版本）
```

1. 如果设置了 `NAUTILUS_TRADER_PATH` 则使用它，否则使用已存在的 `../nautilus_trader_quantity_commission`。
2. 如果目录不存在，则将 `graceyangfan/nautilus_trader` 克隆到 `../nautilus_trader_quantity_commission`。
3. `make bootstrap-deps` 会检出 **CI 固定**版本（`--pin-ci`）。
4. 执行工作区检查。

首次构建和可复现构建应使用固定版本。只有在有意针对其他 Nautilus 检出版本开发时，才使用 `bootstrap-deps-local`。

### Nautilus Trader 固定版本（CI）

| Catalog Capture | Nautilus Trader ref |
|-----------------|---------------------|
| 0.1.x / main | `995d80b95bdee8cc133647f8ded08a5ba9a36a72` |

分支仓库：[graceyangfan/nautilus_trader](https://github.com/graceyangfan/nautilus_trader)，
分支 `codex/quantity-commission-live`。CI 会检出上面的不可变提交。

## 依赖契约

`.github/workflows/ci.yml` 和 `scripts/bootstrap-deps.sh` 中的 `NAUTILUS_TRADER_REF` 指向同一个不可变的项目分支提交。它将官方 develop 与按库存单位计费、精确的毛执行数量、未解决命令保留以及终态数量规范化合并。Predict 直接使用这些 Native API；未修改的上游检出版本不可互换。
当前固定版本包含官方 develop `22a2e15b69fffe9157e6e678499b176b8223212f`
（NautilusTrader 0.70.0）。
Hyperliquid 工具请求完成和部分元数据刷新使用官方实现；该 fork 不再为其携带单独补丁。
Binance 订单簿重放时间戳排序也遵循官方 develop。

参见[数量佣金](../reference/quantity-commission.md)了解支持的账户/费用语义，参见[验证](../reference/predict-validation.md)了解检查。

Arrow 和 Parquet 使用 60.2.0；Native catalog 查询使用 DataFusion 56.0.0。
必须使用当前源码 API。Rust 中的 catalog 查询使用具名 builder，Python 中使用
`query_quotes` / `query_trades`；不提供旧 API 别名。运行时关闭使用
`timeout_disconnection_secs` 和 `delay_post_stop_secs`；已移除的
`shutdown_timeout_secs` 字段会被拒绝。加密期权定义必须分别包含执行价、
权利金和结算货币。请使用当前 schema 的工具定义。

## 工具链

Rust **1.100.1**（`rust-toolchain.toml`）：

```bash
rustup toolchain install 1.100.1
rustup component add rustfmt clippy llvm-tools --toolchain 1.100.1
```

## 项目 Cargo

本项目使用 **huacnlee/cargo**，并在 `scripts/cargo.sh` 中通过发布校验和固定版本。所有 Make 目标、构建/服务脚本、钩子和 CI 均使用此入口。从仓库根目录运行直接命令时，使用 `./scripts/cargo.sh <command>`。从其他位置通过其绝对路径调用时，该包装器仍在工作区根目录运行。

```bash
make install-cargo
./scripts/cargo.sh --version
```

初始化也会安装它。二进制位于 `.tools/cargo/` 下；已禁用自动更新。缓存策略见 `.cargo/config.toml`。rustup 提供编译器、rustfmt 和 Clippy；其系统安装仍可供其他仓库使用。

## 构建

```bash
# 标准公开配置（Binance + Deribit + Hyperliquid + Lighter）
make build-release-capture
# 可部署二进制：./bin/catalog-capture-cli（target/ 仅作为构建缓存）

# 可选：创建自包含的云端部署归档
./scripts/package-cloud.sh --config examples/capture.multi-venue-mainnet.toml

# 所有交易场所
make build-release

# 单一交易场所（debug）
make build-slim FEATURES=venue-deribit

# 更小的二进制文件（编译较慢）
make build-release-small
```

交易场所 feature：`venue-binance`、`venue-bybit`、`venue-deribit`、`venue-okx`、`venue-hyperliquid`、`venue-lighter`、`venue-lighter-ext`、`venue-extended`、`venue-predict` 或 `all-venues`。精简二进制必须包含其 TOML 引用的每个交易场所：

```bash
CAPTURE_FEATURES=venue-binance,venue-predict make build-release-capture
```

`examples/*.toml` 是 CLI 配置，而不是 cargo 示例。

### 磁盘 / 清理

构建中间文件位于 `~/.cargo/targets`；二进制文件仍位于 `target/`。参见[缓存管理](../how_to/build_size.md)。

```bash
make cache-size            # 本地 target + 所有中央缓存
make clean                 # 本项目的本地和中央构建缓存
```

## Python（可选）

`tests/` 下的 catalog 读回探测使用同一个固定 quantity-commission 检出版本的
Python 扩展。请使用该 fork 的 Python 3.13+ 项目环境构建，然后用该环境的解释器运行探测：

```bash
(cd ../nautilus_trader_quantity_commission && \
  PYO3_PYTHON="$PWD/python/.venv/bin/python" make build-debug)
../nautilus_trader_quantity_commission/python/.venv/bin/python \
  tests/python_catalog_probe.py <catalog-dir> <instrument-id>
```

共享导入辅助程序会选择 `../nautilus_trader_quantity_commission/python`。
`NAUTILUS_TRADER_ROOT` 可以显式选择其他检出目录或其 `python/` 目录。更新 fork 后请重新构建扩展；
仅修改 Python 源码不会更新已编译 API。Rust 录制不需要 Python。
