# 分段生命周期

长时间运行的任务可以追加写入活跃临时文件，并在墙上时钟边界进行**封存**，生成 Nautilus 目录可读的 parquet 名称。

## 模式

| 模式 | 行为 |
|------|------|
| **`segment`（默认）** | 在稳定目录下追加；封存使用 `timestamps_to_filename` |
| `chunked`（选择启用的冒烟模式） | 每次刷新 → 新目录 parquet |

实现：

- `lifecycle/segment_support`：`ActivePart`（打开/写入/tick/封存）、孤立文件恢复、路径辅助函数
- `SegmentCaptureSink`：市场编码（`EncodeToRecordBatch`）
- `SegmentCustomDataSink`：自定义编码（`prepare_custom_data_batch`）

## `mode = segment` 时哪些内容使用分段

| 数据族 | 分段（`.part` + 封存） | 备注 |
|--------|--------------------------|------|
| quotes、trades、bars、book_deltas、mark/index/funding、greeks、status、closes | **是** | 市场序列 |
| **自定义数据**（订阅 + 请求，例如 `DeribitBookSummary`） | **是** | `data/custom/{Type}/{id}/…`，没有每秒目录文件 |
| instruments | **否**（始终为 chunked） | 稀疏定义 |

### 默认值（面向生产）

省略 `[output.lifecycle]` 现在表示：

- `mode = "segment"`
- `seal.enabled = true`、`schedule = "06:00"`、`timezone = "UTC"`、每日间隔

### Chunked = 仅用于冒烟测试（不用于生产）

如果**显式**设置 `mode = "chunked"`，且计划包含自定义数据：

- 每次刷新都可能创建一个**新目录 parquet**（在 1 秒 BookSummary 轮询下导致文件爆炸）；
- `validate` / `run` 会发出 **WARNING**（配置仍然有效）；
- 启动日志会记录相同的提示。

实际采集应优先保留默认值（segment）。

## 配置草图

```toml
[output.lifecycle]
mode = "segment"

[output.lifecycle.segment]
row_group_rows = 5000

[output.lifecycle.durability]
sync_interval_ms = 1000

[output.lifecycle.seal]
enabled = true
schedule = "06:00"
timezone = "UTC"
interval_secs = 86400
```

## 文件（Nautilus 布局）

- 活跃（无法通过目录查询）：
  - 市场：`data/{type}/{instrument_id}/{open_ts}-{uuid}.parquet.part`
  - 自定义：`data/custom/{TypeName}/{identifier}/{open_ts}-{uuid}.parquet.part`
- 已封存：使用 Native 时间戳和允许的字母数字身份后缀，命名为 `{start}_{end}_{identity}.parquet`。时间相同的文件范围不会相互覆盖。

当缓冲区/数据族刷新限制触发时，内存内容刷新到活跃 Arrow writer；writer 将行打包成最多 `row_group_rows` 的行组。在行组填满或分段封存前，对应的 `.part` 可能一直是 0 字节，因为这些行仍在 ArrowWriter 内部。**容量计算由模型驱动**（见 `lifecycle/row_group_capacity.rs`），而非随意设定：

| 常量 | 值 | 来源 |
|----------|------:|--------|
| RG 硬上限 | **32,767** | parquet/arrow-rs `i16::MAX`（云端错误：`currently: 32768`） |
| 软容量轮转 | **30,000** | 硬上限 − 2,767 余量（约 91.5%） |
| 云端 BookSummary 速率 | **约 830 行/秒** | 每次轮询约 800–1000 行 × 1 秒轮询（观察到的膨胀） |
| 自定义数据内存刷新 | **1,000** | 一次轮询 |
| 自定义 parquet RG | **50,000** | ≥ 最小值，为 830 行/秒下 24 小时内的软轮转留出 10 倍余量 → 约 1,435 RG/天 |

持久性 tick 只对已发到磁盘的字节执行 **fsync**；它无法使内存中未完成的行组具有崩溃持久性。即使行组已完成，当前恢复 reader 也需要文件 footer 才能读取 part，因此同步间隔不能限定崩溃数据丢失量。它**不得**每秒结束一个行组（这是云端每秒 1 RG 的路径：约 9.1 小时后触发硬故障）。墙上时钟封存（例如 UTC 06:00）会关闭当天文件；下一个事件会惰性打开下一个 part。这可防止已退役或稀疏分区累积空 `.part` 文件。如果错误配置/速率接近硬上限，软容量轮转会在约 30k RG 时封存并重新打开（同一个 UTC 日可能包含多个目录 parquet）。

为任务保持单一稳定的 `catalog_uri`。示例：

- `examples/capture.hyperliquid-perp-daily.toml`：UTC 06:00 的永续合约日文件
- `examples/capture.hyperliquid-hip4-btc-daily.toml`：**HIP-4 每日**工具刷新 + 与合约日边界相同的 **UTC 06:00 封存**
- `examples/capture.multi-venue-mainnet.toml`：HL + Binance L2 + Deribit BookSummary 日分段
- `examples/operator/*-unattended.toml`：长时间期权市场范围运行

HIP-4：市场范围轮询（哪些 YES/NO）与封存（文件日）相互独立。请参阅 [HIP-4 采集](../how_to/hip4_capture.md)。

## 订单簿初始化与重放窗口

源 `OrderBookDeltas` 使用标准 Native `order_book_deltas` schema。源字段、序列号和发布顺序均保留。记录器不会过滤缓存快照已覆盖的源事件，也不会推进源 `ts_init`。缓冲的场所恢复可能先发布获取的快照，再发布更早收到的 diff；这种时间倒退本身并非采集缺口。原始窗口 reader 会保留它。当源创建时间不单调时，Native 回测输入仍需要显式的初始化/研究开始点。

对于每小时 L2 轮转，actor 依次将封存、来自 `OrderBook::to_deltas` 的一个完整 Native 托管订单簿快照、后续源 frame 加入队列。不会进行第二次场所快照订阅或 REST 请求。worker 将该快照写为下一个物理文件的**带标记初始化前缀**，其行数记录在 `capture_initialization_rows` 中。它不会作为实时策略事件发布。未曾更新的订单簿会被跳过；有效且已更新的空订单簿属于一次初始化。

保留此前缀可在原始基线文件被每日清理删除后，使后续小时仍可使用。窗口感知 reader 在连续重放期间跳过所有中间前缀。从保留的小时开始时，仅使用其前缀进行初始化；如果 cache 状态领先于队列中的首批更新，则使用源序列/事件锚点。初始化可能需要预热；它不代表市场事件缺失。无锚点的 L2 窗口无法通过调用方的 `has_book_baseline()` 准入检查。

每个标准市场分段都包含 `capture_window_id` 和 `capture_segment_index`。每小时文件轮转保持同一个逻辑窗口。已知的准入/写入缺口、源 L2 重新初始化、退役或进程重启会开始另一个窗口。中间文件序号缺失也会拆分重放。因此，`x..A + gap + C..y` 是**两次回测**，每次都有全新的 Native 引擎、策略、账户和订单簿。在 C 处初始化无法修复 A 之后缺失的事件。

使用 `read_book_replay_windows` 通过 Native codec 解码并在 BacktestEngine 看到 frame 之前重建 `F_LAST`。对 TradeTick 和完整 Depth 使用 `read_replay_windows`，并将所有必需 feed 对齐到共同的健康范围内。普通 Native 目录查询仍会读取这些文件，但忽略窗口/前缀元数据；原始拼接不实现此重放契约。旧文件没有经过认证的边界，因此会被此 reader 拒绝。

封存操作关闭 footer、同步已完成的文件、在不覆盖的情况下发布，然后在 Unix 上同步目录。Native 文件名后缀源自 part 身份，因此发布后、移除 part 前可以重试。这无法恢复 footer 写入前中断的 part。

每小时计划：

```toml
[output.lifecycle]
mode = "segment"

[output.lifecycle.seal]
enabled = true
schedule = "00:00"
timezone = "UTC"
interval_secs = 3600
```

请参阅[重放入口与证据](../developer_guide/realtime-adapters.md#faithful-replay-across-file-boundaries)。
