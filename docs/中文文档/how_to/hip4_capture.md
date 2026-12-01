# 多交易场所录制（HIP-4 风格标的范围 + 订单簿）

公开**主网**市场数据录制。一个进程可以组合 Hyperliquid 结果轮转、Binance USD-M L2 以及 Deribit 订单簿摘要轮询。

`capture.multi-venue-mainnet.toml` 和 HIP-4 每日配置会在每个 UTC 整点封存普通数据类别。HIP-4 工具按照 `outcomeMeta` 报告的到期时间独立轮转（每日产品目前为 06:00 UTC）。在确认的轮转时，只有被移除的结果分区会被排空并封存；Binance 和共享的永续合约分区保留其按小时划分的文件。已退役结果的迟到数据会被忽略。新结果只有在其定义进入缓存后才会订阅。

文件边界遵循 actor 的处理顺序，而不是按交易所事件时间分桶；迟到的交易场所事件保留其原始 `ts_event`。封存回复确认排队中的数据已刷新且 Parquet 写入器已关闭。恰好同时发生的定时刷新不能替代该操作。新的分段文件会在下一个事件到来时惰性打开。

对于使用相同按小时文件边界的固定永续合约订单簿录制，请使用 [`capture.binance-lighter-btc-sol-perp-books.toml`](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.binance-lighter-btc-sol-perp-books.toml)。它录制 Binance BTC/SOL USD-M 和 Lighter SOL 永续合约的 `book_deltas` 以及成交 tick，并在每个 UTC 整点封存分段。Lighter 适配器会引导初始化其工具注册表，并在增量更新之前发布初始快照；不需要自定义快照请求。所选订单簿也由 Nautilus 维护，并在分段边界处做检查点，检查点会写入新的分段。

## 订阅（频道级别）

| 交易场所 | 数据 | Catalog Capture 如何映射 |
|-------|------|-----------------------------|
| Hyperliquid | 活跃结果的工具 | `[[capture.hip4_universe]]` → `instruments` |
| Hyperliquid | BBO（YES/NO） | `quotes` → QuoteTick |
| Hyperliquid | 成交 tick（YES/NO） | `trades` → TradeTick |
| Hyperliquid | L2 快照（滚动 YES/NO） | `[capture.hip4_rolling]` → `book_deltas` |
| Binance Futures | 成交 tick | `[[capture.trades]]` |
| Binance Futures | 最快的 L2 增量 | `[[capture.book_deltas]]` `L2_MBP` **`depth = 50`** |
| Deribit | 订单簿摘要 | `[[capture.custom_data_requests]]` `DeribitBookSummary` |

### Binance L2

Nautilus Binance Futures 会将 depth 值映射到交易场所的数据流，因此它不只是本地快照大小的提示。取值 **5、10 和 20** 会选择 Binance 的 **100ms** 部分深度数据流。取值 **50、100、500 和 1000** 会选择不限速的 **`{symbol}@depth@0ms`** 差分数据流。如果省略，当前适配器默认为 **1000**。生产研究录制使用 50，即最小的全差分引导深度：

```toml
[[capture.book_deltas]]
instrument_id = "BTCUSDT-PERP.BINANCE"
book_type = "L2_MBP"
depth = 50
```

仅在有意使用较低数据量的 100ms 部分深度配置时才使用 `depth = 20`；不得将其描述为 50ms 或不限速的数据源。

`depth = 50` 会减少初始 REST 快照和引导阶段的内存，但它并不是运行时深度的硬性上限：后续的全差分数据流可能包含前 50 档之外的更新，并且由 Nautilus 管理的订单簿可能会增长。

### HIP-4 风格自动轮转

启用 `[runtime.hip4_universe_refresh]` 时：

1. 按自适应计划轮询 Hyperliquid `outcomeMeta`
   （远离到期时处于空闲节奏，接近到期时加快）。每个环境的一次请求服务于其配置的所有 Daily 选择器。actor 在继续消费市场数据的同时检查已完成的结果。
2. 解析下一个匹配的市场（例如 BTC `priceBinary` `1d`）。
3. **取消订阅**之前的计划，**引导**新工具。
4. 对报价/成交/……采用**先就绪再订阅**：只有在新工具进入 actor 缓存（`on_instrument`）之后才订阅。如果尚未就绪，该 id 保持为 **pending**，客户端会以自适应退避（1s→…→60s，仅轮询）重新请求，直到缓存就绪或下一次轮转将其清除，**没有固定的订阅前等待，也没有总等待时间上限**。只有在 pending 非空时才会运行该工作（而非全天运行）。
5. 当 `purge_removed_instruments = true`（默认）时**清除已到期的结果**：调用 Nautilus `Cache::purge_instrument`，它会删除定义**以及**缓存所持有的报价/成交/订单簿/标记价格/……，使 RSS 不会随每日轮转而增长。永续合约参考数据会被保留。

### 录制前检查实时二元期权标的范围

每日配置是 `examples/capture.hyperliquid-hip4-btc-daily.toml`。它将 HIP-4 报价和成交以及 Binance BTC USD-M 永续合约 L2 和成交写入 `./data/hyperliquid-hip4-btc-daily/`，并按 UTC 小时封存。永续合约的 `depth = 50` 选择的是 `@depth@0ms` 差分数据流，而不是固定深度快照。该配置不使用 Spot SBE。请使用 `examples/capture.predict-crypto-updown.toml` 在独立的进程和目录中运行 Predict。参见[云端录制](cloud_capture.md#独立的-hip4-和-predict-录制器)。

不要在配置中放入 HIP-4 问题或结果 ID。它们被有意设计为短期存在。下面的预检会调用 Hyperliquid `outcomeMeta`，解析配置的 `underlying` / `period` / `market_class`，并打印当前选中的 YES/NO Nautilus 工具 ID，而不会打开录制器，也不需要凭据：

```bash
./scripts/cargo.sh run -p catalog-capture-cli --features venue-hyperliquid -- run \
  --config examples/capture.hyperliquid-hip4-btc-daily.toml \
  --dry-run-resolve --print-option-universe
```

结果只是某一时刻的观察。在下一次市场轮转时，运行时会重复同样的解析，等待新定义进入 Nautilus 缓存，然后订阅新结果并退役旧的一对。除非实时预检报告 Hyperliquid 已更改其发布的元数据字段，否则请保持 `market_class = "priceBinary"` 和语义选择器（`BTC`、`1d`）不变。

### BTC/ETH 15 分钟滚动录制

使用 [`capture.hyperliquid-hip4-15m.toml`](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.hyperliquid-hip4-15m.toml) 录制 Outcome.xyz（`venue:out`）主网市场以及连续的 Binance BTC/ETH USD-M 永续合约 L2/成交。需要 `venue-hyperliquid,venue-binance`。该配置还会录制 Hyperliquid BTC/ETH 永续合约的标记价格和指数价格。滚动录制会订阅两个结果方向上显式选择的数据流，并将原生 BBO 报价存储在目录中的 `data/quotes/<instrument_id>/` 下。

```bash
./scripts/cargo.sh run -p catalog-capture-cli -- run \
  --config examples/capture.hyperliquid-hip4-15m.toml
```

通过普通的录制表选择滚动数据流。对于仅 BBO 的录制，请将以下选择与该配置的运行时、输出和交易场所设置一起使用。

```toml
[capture.hip4_rolling]
venue_id = "hyperliquid_main"
underlyings = ["BTC", "ETH"]

[[capture.quotes]]
hip4_rolling = true
```

添加带有 `hip4_rolling = true` 的 `[[capture.trades]]` 以录制成交。添加带有 `hip4_rolling = true` 和 `book_type = "L2_MBP"` 的 `[[capture.book_deltas]]` 以录制 L2。每个表启用其各自的订阅和写入器。至少需要一个滚动市场数据表。每个选中的 YES/NO 对都会录制工具定义。静态 `instrument_id` 条目可以与滚动选择器共存，但需位于不同的表条目中。现有配置必须添加这些显式表才能保留其所选数据流。独立的滚动配置包含全部三种。

[`capture.hip4-binance-btc-eth.toml`](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.hip4-binance-btc-eth.toml) 组合了 HIP-4 BTC/ETH 当前 YES/NO 的 BBO 和成交、Hyperliquid BTC/ETH 永续合约标记价格、Predict BTC/ETH 15m YES 深度和成交（包含两个工具定义），以及 Binance BTC/ETH Spot SBE L2 增量和成交。它需要 `venue-hyperliquid,venue-predict,venue-binance`。请通过[凭据](credentials.md)中描述的被忽略文件配置 Predict 和 Spot SBE 凭据。

`[capture.hip4_rolling]` 会为当前 UTC 刻钟选择 BTC/ETH `template:binaryPrice` 结果。它要求 USDC、对应标的资产的 USDC 永续合约标记价格、60 秒结算 TWAP，以及预期的 YES/NO 方向标签。已到期、未来、其他提供方以及含义不明确的市场不能替代当前市场。15 分钟的时间表是针对该提供方的显式录制策略；`seconds:60` 是结算 TWAP 的长度，而不是市场的持续时间。行权价仍是交易场所的 `threshold`，不假设其等同于 Predict 的开盘参考价。

结算比较的是截至到期时 Hyperliquid **永续合约标记价格**的 60 秒 TWAP 是否严格高于给定阈值。录制原生标记价格和预言机数据流，以保留其外部输入和平滑处理。Binance USD-M L2/成交提供外部参考市场。现货数据在可用时可以从独立的 Predict/Spot 目录中关联。参见 [Hyperliquid 标记价格构建](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/robust-price-indices)和[现货预言机构建](https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/oracle)。

生命周期遵循 Predict 录制器的当前窗口交接方式：

1. 通过公开 REST `outcomeMeta` 发现当前市场。
2. 通过现有的 Native Hyperliquid 适配器加载其工具。一旦写入器确认两个工具定义，就订阅录制表所选的 YES 和 NO 数据流。
3. 在刻钟边界处发现新的当前 ID。缺失的市场和失败的发现每隔 `retry_secs`（默认 2）重试一次；BTC 和 ETH 共享一个进行中的 HTTP 请求。HTTP 在 actor 之外运行，并在停止时被取消。
4. 在短暂的交接期间保留前一个市场。按 L2、BBO、成交的优先级顺序，使用第一个启用的数据类别作为就绪基准。等待两个新方向的初始快照或 tick，然后为这些分区排队一次刷新。在写入器刷新期间，actor 继续处理事件。只有在成功确认之后，才退役旧订阅并封存其分区。确认覆盖到 sink 的投递。Parquet 文件尾在封存时写入。影响候选市场的写入器故障会使该次交接失去资格。
5. 保留待定市场的订阅，直到其就绪或该市场到期。发现定义缺失的新市场会触发一次 Native 刷新。BTC 和 ETH 共享该请求，适配器的周期性刷新提供兜底。滚动定时器会在所选定义出现在缓存中时提交它们。如果后继市场在到期后 `handover_grace_secs`（默认 60）内仍未就绪，则封存并取消订阅前一个市场，并将缺失的交接记录到 `metadata/hip4_rolling_gaps.jsonl`。发现过程会继续。取值为 0 时，如果没有后继市场就绪，则在到期时立即退役前一个市场。每个资产保留的状态限定为一个当前市场和一个进行中的交接。

通常只订阅当前市场。交接期间新旧市场会暂时重叠；新 ID 已处于其当前窗口中。初始为空的订单簿是有效的快照。启用 L2 时，就绪仅取决于订单簿快照。仅 BBO 的录制会等待每个方向出现双边报价，仅成交的录制会等待每个方向出现一笔成交。安静或单边的市场可能会一直处于待定状态直到到期，而其启用的数据流会继续录制。当原生 BBO 同时包含买价和卖价时，适配器会发出一个 `QuoteTick`。单边的 BBO 消息会被跳过。因此，即使订阅确认成功，其数据流的文件和行数也可能少于 L2。原生适配器负责 WebSocket 重连和订阅恢复。该配置使用 REST 边界发现；不会额外添加单独的元数据套接字。

对于在 7.4 GiB 主机上的长时间运行，下面的示例为优雅关闭预留了余量。请根据主机或容器的预算设置 RSS 阈值。

```toml
[runtime.pressure]
max_rss_bytes = 4294967296
max_data_queue_depth = 100000
```

进程每 30 秒记录一次其 RSS（在 macOS 上为峰值 RSS）、Native 数据事件队列深度，以及写入器队列的字节数和最旧条目的存在时间。配置的限制会在达到 RSS 阈值时，或在队列深度达到或超过阈值持续 10 秒后停止运行。随后该次运行会在 `metadata/capture_quality.jsonl` 中被记录为失败。两个限制都是可选的。

固定版本的 Native 适配器负责构造工具并维护其自身的线路注册表。Catalog Capture 会为其录制/缓存定义补充模板 `time` 到期时间、配置的窗口开始时间，以及一份未经修改、保留部署者和费用元数据的 `hip4_raw` 副本。现有的工具 ID、报价代币和精度仍以适配器为准。重复的定义回调在每次激活中只记录一次。这种补充仅在录制器本地进行。

请录制**两个方向的工具、订单簿快照、BBO 报价和成交 tick**。Hyperliquid 会合并 YES/NO 流动性。每个方向仍有其自身的成交数据流和投递覆盖范围。在证明所有字段和恢复路径都能无损重建之前，请保留两份数据记录。将两个订单簿视为共享流动性的不同视图。Native 将每个 Hyperliquid `l2Book` 快照编码为带有 `F_SNAPSHOT` 和 `F_LAST` 标志的 `CLEAR + ADD` 批次。

15 分钟结果的订单簿、报价和成交分区会跨越 UTC 整点边界保持打开，并在退役或关闭时封存。固定参考数据源保持订阅并按小时封存，由托管订单簿检查点初始化新的 L2 分段。请保留 `ts_event` 和 `ts_init`；录制器在同一时间接收数据，并不意味着 HIP-4 的标记价格 TWAP 与 Predict 独立规定的结算数据源等价。

参考资料：[结果元数据和模板](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/spot)、[合并的结果订单簿](https://hyperliquid.gitbook.io/hyperliquid-docs/hyperliquid-improvement-proposals-hips/hip-4-outcome-markets)，以及[该提供方的 SDK](https://github.com/Outcome-xyz/hip4)。

### 期权标的范围（Deribit / Bybit / OKX）

在到期 / ATM / OI 轮转之后，采用与 HIP-4 相同的内存策略：

- `[runtime.option_universe_refresh] purge_removed_instruments = true`（**默认**）
- 取消订阅并清除运行时状态，然后对被移除的期权调用 `Cache::purge_instrument`
- 保留**永续合约**以及仍在活动录制计划中的任何 id（静态或其他标的范围）
- **不会**删除磁盘上的目录 parquet 文件

单元测试覆盖 HIP-4 轮转延迟 → 就绪后订阅、HIP-4/期权清除保护，以及选择/自适应延迟；实时冒烟测试仍需要网络。

## Deribit 订单簿摘要频率

`get_book_summary_by_currency` 是**每个币种一次公开 HTTP 调用**（而不是每个行权价一次）。

| 设置 | 建议 |
|---------|----------------|
| Deribit 非撮合类公开预算 | 约 **20 rps** 级别（与其他 REST 共享） |
| 我们的下限 | `interval_secs >= 1` |
| 高频录制 | **`interval_secs = 1`**、`overlap_policy = "skip"`、`request_timeout_secs = 5` |
| 总量保护 | 除非有意提高预算，否则将请求任务总量保持在约 2 rps 以下 |

在 1s 间隔且只有一个 BookSummary 任务时，负载约为 **1 rps**，为同一 IP 上的其他 Deribit 调用留有余量。

### 文件布局（使用 `output.lifecycle.mode = segment`）

BookSummary 是**自定义数据**，但使用与市场序列**相同的分段生命周期**：

- 约 1 Hz 轮询 → 行追加到 `data/custom/DeribitBookSummary/…/{open_ts}.parquet.part`
- **不是**每秒一个目录 parquet 文件
- 在混合配置中于**每个 UTC 整点**（或关闭时）封存 → 正式的 `{start}_{end}.parquet`

默认生命周期是 **`segment`**（`.part` + 封存）。显式的 `mode = "chunked"` **仅用于冒烟测试**：当同时配置了自定义数据时，`validate` / `run` 会打印 WARNING。参见[分段生命周期](../concepts/segment_lifecycle.md)。

## 两个时钟（不要混淆）

| 时钟 | 作用 | 时机 |
|-------|----------------|------|
| **HIP-4 标的范围刷新** | HTTP outcomeMeta → 新的 YES/NO 集合 → **取消旧订阅 / 订阅新标的** | 自适应：空闲时约 1800s，接近到期时约 10s，与到期时间对齐 |
| **分段封存** | 将活动分段封存为 Nautilus `{start}_{end}.parquet` 名称 | 在这些生产配置中为每个 UTC 整点 |

在 06:00 UTC，按小时的文件边界与每日结果到期时间重合。结果订阅只有在发现过程确认后继市场且其定义就绪后才会切换。文件封存独立运行。

## 轻量运行时（内存 / CPU）

录制节点默认值（在代码中，受精简实盘节点启发）：

| 选项 | 值 | 原因 |
|------|-------|-----|
| `CacheConfig.save_market_data` | `false` | 禁用数据库持久化；内存历史记录仍由单独的上限约束 |
| `data_capacity` / `bar_capacity` | 1 / 1 | 保留最新一条数据／bar，同时录制 actor 记录每个回调 |
| Binance `instrument_provider` | `load_all=false` + 计划 `load_ids` | 避免加载整个期货标的范围 |
| HL `update_instruments_interval_mins` | 1 | 轮转期间优先使用最新的工具定义 |
| `flush_rows` / `max_buffer_*` | 在多交易场所示例中设置得较紧 | 在 L2 负载下限制录制队列 |
| Metrics HTTP | 可选的 `runtime.metrics` | 无需重型工具即可获取 RSS + dropped_items |

监控（启用指标时）：`http://127.0.0.1:9108/metrics`，关注 `catalog_capture_process_rss_bytes`、`dropped_items`、`active_partitions`。

## 示例配置（主网 / 实时）

```bash
# Combined multi-venue
./scripts/cargo.sh run -p catalog-capture-cli -- run \
  --config examples/capture.multi-venue-mainnet.toml

# Hyperliquid universe only
./scripts/cargo.sh run -p catalog-capture-cli -- run \
  --config examples/capture.hyperliquid-hip4-btc-daily.toml

# Deribit book summary only (1s poll)
./scripts/cargo.sh run -p catalog-capture-cli -- run \
  --config examples/capture.deribit-btc-book-summary.toml
```

目录根始终位于本地（`file://./data/…`）。
