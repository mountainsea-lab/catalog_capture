# 目录布局

仅与 Nautilus Trader Rust `ParquetDataCatalog` 对齐，不提供替代布局。

## 官方目录树

```text
{catalog_root}/
  data/
    {instrument_class}/{instrument_id}/{start}_{end}.parquet  # e.g. binary_option
    quotes/{instrument_id}/{start}_{end}.parquet
    trades/{instrument_id}/{start}_{end}.parquet
    order_book_deltas/{instrument_id}/{start}_{end}.parquet
    order_book_depths/{instrument_id}/{start}_{end}.parquet
    mark_prices/{instrument_id}/{start}_{end}.parquet
    index_prices/…  funding_rate_update/…  bars/…  option_greeks/…
    custom/{TypeName}/[{identifier}/]/{start}_{end}.parquet
```

- `{start}_{end}` = Nautilus `timestamps_to_filename`（对文件系统安全的 ISO-8601）。
- `{instrument_id}` = `urisafe_instrument_id`（例如 `BTCUSDT-PERP.BINANCE`）。
- 类型文件夹名称来自为每种目录数据类型实现的持久化 `CatalogPathPrefix` 契约（`quotes`、`trades`、`order_book_deltas`、`mark_prices` 等）。

## 本项目的写入方式

| 模式 | Writer | 最终文件 |
|------|--------|----------|
| **chunked** | `write_to_parquet` / `write_instruments` / `write_custom_data_batch` | 仅使用官方路径 |
| **segment**（`mode=segment` 时用于市场 + 自定义数据） | 追加 `*.parquet.part`，通过 `timestamps_to_filename` 封存 | 活跃 part 不可查询；已封存文件符合目录命名 |
| **instruments** | 始终为 chunked | 稀疏定义；没有日分段 |
| **segment**（可选生命周期） | 在相同 `make_path` 目录下追加；封存时使用 `timestamps_to_filename` 重命名 | 最终布局相同；活跃临时文件为 `*.parquet.part`（不查询） |

配置：

```toml
[output]
catalog_uri = "file:///path/to/catalog"
layout_compatibility = "rust_canonical_only"  # only accepted value
```

## 不属于目录数据契约的内容

`{catalog_root}/metadata/` 下仅供操作员使用的可选文件，即 lineage / run 记录。回测 loader 仅对 `data/` 使用 `ParquetDataCatalog`。

## 升级现有目录

Nautilus v0.66 延续了 v0.65 中持久化重构 #4959 引入的开放 Arrow/Parquet schema。旧版 Nautilus 写入的目录无法与普通查询混合格式兼容。使用升级后的 reader 前，请将它们迁移到单独的空目标：

```bash
nautilus catalog migrate-parquet /path/to/catalog-old /path/to/catalog-v065
```

源目录会被保留。本项目的新采集直接使用当前 schema，包括 UTC 纳秒时间戳，以及价格、数量和订单簿数据的开放 Arrow 表示。

## 验证

```bash
./scripts/cargo.sh test -p catalog-capture-core --lib catalog_layout
# roundtrip: write quotes → ParquetDataCatalog::quote_ticks
```
