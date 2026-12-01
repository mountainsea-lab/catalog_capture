# 快速入门

完成[安装](installation.md)后，在**仓库根目录**执行：

```bash
make bootstrap-deps
make build-release-capture

./bin/catalog-capture-cli validate \
  --config examples/capture.multi-venue-mainnet.toml
```

离线布局验证（无需网络）：

```bash
./scripts/cargo.sh test -p catalog-capture-core --lib catalog_layout
```

## 首次实时运行（主网）

公开市场数据，无需 API 密钥。

```bash
# 短暂冒烟测试（约 2 分钟）
CAPTURE_SECONDS=120 ./scripts/run-mainnet-capture.sh

# 或持续运行（直到 Ctrl+C / SIGTERM）
./scripts/run-mainnet-capture.sh
# 默认配置：examples/capture.multi-venue-mainnet.toml
```

数据位于 `./data/`（已加入 gitignore）。目录布局见[目录布局](../concepts/catalog_layout.md)。

## 其他起步配置

| 目标 | 配置 |
|------|--------|
| 多交易场所主网 | `examples/capture.multi-venue-mainnet.toml` |
| Predict BTC 5m Up/Down | `examples/capture.predict-native.toml`（需要 API 密钥） |
| 仅 HL universe | `examples/capture.hyperliquid-hip4-btc-daily.toml` |
| Deribit BookSummary | `examples/capture.deribit-btc-book-summary.toml` |

参见 [examples/README.md](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/README.md)。标准四交易场所构建之外的配置文件需要其文档说明的 Cargo feature 集合；示例索引在每个配置旁列出了确切的 feature。

## 后续

- [云端采集](../how_to/cloud_capture.md)
- [从 catalog 进行 Rust 回测](../how_to/rust_backtest_from_catalog.md)
- [无人值守采集](../how_to/unattended_capture.md)
