# 刷新与轮转

采集默认将行缓存在内存中，并刷新到开放的分段 part（`mode = segment`）；也可以选择将其写入完整的目录 parquet 文件（`mode = chunked`，仅用于冒烟测试）。

TOML 仍公开基准 `flush_rows` / `row_group_rows`。运行时 actor 应用**按数据族划分的刷新配置**（`catalog_capture_core::flush_profile`），因此 L2 和 BookSummary 不共用同一数值。

## 默认值（通用实时采集）

```toml
[output]
flush_rows = 5000
flush_interval_ms = 1000
max_buffer_bytes = 33554432   # 32 MiB
queue_capacity = 10000        # ingress queue depth — not the row flush threshold
```

## 20,000 是“那个”刷新阈值吗？

| 旋钮 | 作用 | 约 20k 是否合理？ |
|------|------|------------------|
| `queue_capacity = 20000` | 等待数据族 worker 处理的项 | 多场所（L2 突发）场景下**是** |
| `row_group_rows` / **book_deltas** 数据族配置 | 内存 → 开放 `.part` 的批大小 | **是**（约 20k），速率高 |
| **BookSummary / mark / quotes** 同样使用 20k | 会在 RAM 中保留许多次轮询/许多 tick | **否**，custom 使用约 **1k**、marks 约 **100**、quotes 约 **500** |

## 运行时数据族配置（分段、多场所）

| 数据族 | 内存刷新 | Parquet 行组 | 备注 |
|--------|----------|-------------|------|
| book_deltas | max(configured, 20k)，上限 50k | 相同 | 配置 C |
| book_depth | 512 | 相同 | 完整快照；每行有多个档位 |
| trades | 2,000 | 相同 | 中等 |
| quotes | 500 | 相同 | 稀疏结果 |
| mark / funding / status | 100 | 相同 | 非常稀疏 |
| **custom (BookSummary)** | **1,000** | **50,000** | 高频轮询；每个 RG 包含多次轮询（远低于 32k RG/文件/天） |
| instruments | 50 | n/a | 始终为 chunked |

`flush_rows` / `row_group_rows` **&lt; 200** 的冒烟配置保持不变（两个旋钮都维持很小的值）。

## 分段间隔

使用 `mode = segment` 时，worker 使用相互独立的绝对截止时间（持续繁忙的数据族队列不会使任何一个计时器得不到执行）：

1. 每隔 `flush_interval_ms`，按**间隔刷新**将数据族缓冲区写入活跃的 Arrow parquet writer；行数和字节数阈值可能更早触发刷新。
2. 每隔一个正值 `durability.sync_interval_ms`，**tick** 对 writer 已发出的字节执行 fsync（**不会**调用 `ArrowWriter::flush` 或封存行组）。零会禁用周期性同步 tick，但不会禁用间隔刷新。

更改 fsync 间隔不会改变内存刷新截止时间。计时器仍需等待当前 worker 批次完成；这些间隔是调度目标，而不是硬性延迟上限。

Arrow 可能将未完成的行组保留在内存中，因此即使已接受行，稀疏流的活跃 `.parquet.part` 也可能存在但大小为 0 字节。该 part 无法通过目录查询。完整行组会更早写出；封存（或优雅关闭）会关闭最后一个行组，并将 part 重命名为目录 parquet。

Predict 配置使用两秒刷新和十秒周期性 fsync。与两秒 fsync 相比，这将周期同步次数减少五倍，同时不改变缓冲刷新或市场节奏。这是暂定的吞吐量选择；一次耗时较长的同步仍可能耗尽有限队列。封存始终会同步已完成的文件。

fsync 并不等同于 Parquet 提交：当前恢复 reader 还需要由 close 写入的文件 footer。异常退出可能使整个活跃 part 无法读取，包括其中已写入的行组。因此，fsync 间隔并不是崩溃数据丢失量的上限。请参阅[持久性与重放审计](../developer_guide/realtime-adapters.md#durability-and-resource-interpretation)。

如果开放 part 接近 **30,000** 个已刷新的行组（软上限 = `i16::MAX − 2767`），sink 会在日内封存并重新打开，避免 parquet 的 **32,767** 硬上限导致任务中止。推导过程和云端速率检查位于 `row_group_capacity` 单元测试中。

## 轮转策略

通用、期权市场范围、自定义数据和多场所策略采集应使用**每日 UTC 06:00** 封存。这可以减少文件数量和边界处理，同时限制活跃 writer 的内存。进程或主机突然故障时，当前 reader 可能无法恢复活跃且未关闭的 part；优雅关闭和 supervisor 不能取代明确的崩溃持久性契约。

仅当高频 L2 订单簿配置要求每小时均可独立重放时，才使用**每小时封存**。此类配置会在每个小时边界的标准 `book_deltas` 文件中保留一个带标记的托管订单簿初始化前缀。窗口感知 reader 在连续重放期间跳过中间前缀。不要将每小时轮转设为全局默认值：它每天为每个工具增加 24 次封存事件和快照批次，却不会改善稀疏 quotes、trades、Greeks 或自定义数据的采集。

参考配置遵循这一划分：`capture.multi-venue-mainnet.toml` 和期权市场范围/操作员配置使用每日 UTC 06:00 默认值，而 `capture.binance-lighter-btc-sol-perp-books.toml` 是显式的每小时 L2 配置。

## 配置（非多流时以主要数据族为准的 TOML）

| 配置 | 用途 | 基准行数 | 间隔 | max_buffer |
|---------|-----|---------------|----------|------------|
| A 通用实时 | quotes/trades | 5k | 1s | 32 MiB |
| B 无人值守 | 混合 | 5k | 5s | 64 MiB |
| C Book deltas | 仅 L2 | 20k | 1s | 128 MiB |
| D 稀疏 / 请求 | 轮询 | 1k | ≥ 轮询间隔 | 16 MiB |
| E 冒烟 | 强制刷新 | 3 | 250ms | 64 KiB |

监控 `/metrics`：`dropped_items`、`active_partitions`、`flush_reasons`、`catalog_capture_custom_data_request_*`。

诊断积压时，还应检查每个数据族的 `oldest_queued_seconds`、`in_flight_items`、`in_flight_bytes`、`worker_busy_seconds`、`active_writers` 和 `operation_seconds_{count,sum,max}`（操作：`queue_wait`、`sink_write`、`sink_sync`、`sink_seal`）。队列排空不会等待文件轮转。分区刷新将数据交给 Arrow；未完成的行组仍可能占用编码器内存。每小时封存并不等于每小时内存刷新，缩短封存周期也无法解决输入突发。有关计时和有界故障历史语义，请参阅[流水线观测](../developer_guide/realtime-adapters.md#pipeline-observations-and-partition-failures)。

## 自包含的每小时订单簿分段

若要使订单簿文件无需前一小时即可重放，请配置 `seal.interval_secs = 3600`。actor 先封存旧 part，再向新 part 提交一个完整的托管订单簿初始化批次。其前缀行数记录在 Parquet schema 元数据中；schema 仍为标准 Native `order_book_deltas`。一条分组消息以原子方式准入。使用窗口感知 reader，可在完整重放期间跳过中间前缀，或从第一个保留的前缀初始化。普通目录拼接会忽略这些元数据，也不会实现相同的回调事件带。已知缺口始终要求分别进行使用全新引擎的回测。

分段封存详情见[分段生命周期](segment_lifecycle.md)。

数据族入口队列按估算的 payload 字节数执行其解析后的 `max_bytes` 限制，并按消息数执行其解析后的 `capacity` 限制。通过 `output.queues.<family>` 配置；省略的字段继承 `queue_capacity` 和 `queue_max_bytes`。如果未显式设置队列字节限制，旧版回退值为 `max_total_buffer_bytes`。这与聚合分区缓冲区上限相互独立。worker 可以持有一个已排空的队列预算，同时 producer 填充下一个队列。除数据族行数限制外，Parquet 原生的 `set_max_row_group_bytes` 也使用 `max_buffer_bytes` 作为估算的编码行组目标。编码器开销和 Native 引擎队列不受这些上限约束。除行缓冲指标外，还应监控 `catalog_capture_queued_bytes` 和进程 RSS。
