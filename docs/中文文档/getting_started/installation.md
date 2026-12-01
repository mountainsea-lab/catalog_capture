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
| 0.1.x / main | `c4377894cf7a46a6643f084a1188cd425a73034f` |

## 依赖契约

`.github/workflows/ci.yml` 和 `scripts/bootstrap-deps.sh` 中的 `NAUTILUS_TRADER_REF` 指向同一个不可变的项目分支提交。它将官方 develop 与按库存单位计费、精确的毛执行数量、未解决命令保留以及终态数量规范化合并。Predict 直接使用这些 Native API；未修改的上游检出版本不可互换。
当前固定版本对应 NautilusTrader 0.70.0；具体提交以仓库根目录 `Cargo.toml` 和当前同级 `nautilus_trader` 依赖为准。

参见[数量佣金](../reference/quantity-commission.md)了解支持的账户/费用语义，参见[验证](../reference/predict-validation.md)了解检查。

## 工具链

Rust **1.100.1**（`rust-toolchain.toml`）：

```bash
rustup toolchain install 1.100.1
rustup component add rustfmt clippy --toolchain 1.100.1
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

`tests/` 下的实时探测可能需要来自相同 Nautilus 修订版的 PyO3。Rust 产品路径不需要它。
