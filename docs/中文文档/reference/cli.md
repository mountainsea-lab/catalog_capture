# CLI 参考

二进制文件：`catalog-capture-cli`。

## 采集

```bash
./scripts/cargo.sh run -p catalog-capture-cli -- run --config <path.toml>
```

实用的预检标志：

| 标志 | 用途 |
|------|---------|
| `--dry-run-resolve` | 解析动态期权/HIP-4 范围，打印报告，然后退出 |
| `--print-option-universe` | 在继续采集之前打印解析后的范围报告 |
| `--skip-post-run-report` | 在有界运行后跳过自动期权范围检查 |

## 配置

```bash
./scripts/cargo.sh run -p catalog-capture-cli -- validate --config <path.toml>
./scripts/cargo.sh run -p catalog-capture-cli -- print-effective-config --config <path.toml>
```

采集系列包括原生 `[[capture.book_depth]]`（工具 ID、L2 订单簿类型和可选深度）以及 `[[capture.trades]]`。滚动 Predict 配置通过 `record_depth` 和 `record_trades` 元数据选择这些采集项；`record_snapshot="false"` 会禁止生成自定义快照文件。参见 [Predict 采集](../how_to/predict-market-data.md)。

Prophet 配置使用 `kind = "prophet"` 和 `id = "PROPHET"`。在 `[[capture.book_depth]]` 中选择 `<marketId>-0.PROPHET`，设置 `book_type = "L2_MBP"`，并省略深度限制。在 `[[capture.custom_data]]` 中使用 `ProphetLastTradePrice`，以十进制市场 ID 作为其标识符。参见 [Prophet 采集](../how_to/prophet-capture.md)。

匹配体育配置使用 `[capture.matched_sports]`，而非固定工具 ID。有关匹配、双边活跃度选择和赛事退役，参见[匹配体育采集](../how_to/matched-sports-capture.md)。`validate` 仅检查配置，不会发现实时配对范围。

## 期权范围

| 子命令 | 用途 |
|------------|---------|
| `resolve-option-universe` | 在不启动采集的情况下解析实时场所元数据 |
| `inspect-option-universe` | 汇总解析沿袭关系 |
| `validate-option-universe-metadata` | 检查解析元数据 |
| `validate-option-universe-readback` | 目录读回 |
| `validate-option-universe-catalog` | 磁盘上的 parquet 检查 |
| `validate-option-universe` | 完整套件 |

```bash
./scripts/cargo.sh run -p catalog-capture-cli -- validate-option-universe \
  --catalog-uri file://./data/deribit-btc-universe-autorefresh \
  --config examples/capture.deribit-btc-universe-autorefresh.toml \
  --option-universe-format text
```

对任意子命令使用 `--help` 查看标志。

## 订单簿重放验证

验证 Nautilus 的 Rust `OrderBook` 实现能否重建规范订单簿 Parquet 数据。默认情况下，还要求每个已封存分段均包含一次 `F_SNAPSHOT` 重置。目录查询按时间戳排序，因此即使写入器先提交了重置，延迟行仍可能出现在该重置之前。

```bash
./bin/catalog-capture-cli validate-order-book \
  --catalog-uri file://./data/binance-lighter-btc-sol-perp-books \
  --instrument-id BTCUSDT-PERP.BINANCE \
  --instrument-id SOLUSDT-PERP.BINANCE \
  --instrument-id SOL-PERP.LIGHTER \
  --format text
```

仅对不是以可独立重放分段形式写入的旧分块目录使用 `--allow-missing-segment-snapshots`。
