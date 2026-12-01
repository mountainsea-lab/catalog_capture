# Predict 市场数据录制

BTC 5m 使用 `examples/capture.predict-native.toml`；BTC/ETH/BNB 5m 和 15m，以及 Binance Spot SBE L2 和成交，使用 `examples/capture.predict-crypto-updown.toml`。从仓库根目录运行：

```bash
./scripts/cargo.sh run -p catalog-capture-cli --no-default-features \
  --features venue-predict,venue-binance -- \
  validate --config examples/capture.predict-crypto-updown.toml

./scripts/cargo.sh run -p catalog-capture-cli --no-default-features \
  --features venue-predict,venue-binance -- \
  run --config examples/capture.predict-crypto-updown.toml
```

将凭据保存在已忽略的 `env/` 文件中；参阅[凭据](credentials.md)。组合配置同时需要 Predict 和 Binance SBE 凭据。

## 输出和轮换

每个 `PredictCryptoUpDown` 选择器无需固定 ID 即可发现当前市场。它会发布两个结果的 `BinaryOption` 定义，并录制 YES 视图：

```toml
[[capture.custom_data]]
type_name = "PredictCryptoUpDown"
[capture.custom_data.metadata]
price_feed_symbol = "BTCUSDT"
title_asset = "Bitcoin"
interval_secs = "300"
record_snapshot = "false"
record_depth = "true"
record_trades = "true"
```

`custom_data` 配置发现订阅。当 `record_snapshot=false` 时，快照仍作为内部选择信号，但不会创建自定义快照写入器。Native 文件使用普通 Nautilus 目录 schema：

```text
data/order_book_depths/<market>-1.PREDICT/*.parquet
data/trades/<market>-1.PREDICT/*.parquet
data/binary_option/<outcome instrument>/*.parquet
```

确切的工具元数据布局遵循 Native 目录。需要额外的交易场所字段时，设置 `record_snapshot="true"`。现有配置中其默认值为 true；深度和成交默认为 false。必须至少启用一个系列。这些选项不会改变市场选择身份。对于固定工具，使用带 `instrument_id`、`book_type="L2_MBP"` 和可选正数 `depth` 的 `[[capture.book_depth]]`，并使用普通 `[[capture.trades]]`。

后继市场的第一个有效快照会确认轮换。录制器接纳其 Native 数据流，释放旧关注项，并仅封存已退役工具的分区。每个选择器独立轮换。显式策略所有者可以保留旧市场。组合配置中的每小时封存也会限制 Native 分段；关闭时会刷新并封存剩余 part。

## 数据流和策略订阅

`predictOrderbook/{marketId}` 提供完整的 YES 订单簿。快照、Native 深度和报价消费者共享一个物理订阅。深度使用现有适配器转换，保留完整深度、按最优优先排序并移除零数量。NO 深度对价格取补并交换两侧。活跃连接中最新且可接纳的来源快照可初始化新接纳的深度流。较旧的来源时间戳不能使其回退；相同时间戳和空订单簿仍然有效。重连会使初始化就绪状态失效，直到收到可接纳的新快照。接纳并非历史重放；加入共享 Native 数据流的消费者会收到后续发布。

`predictTrades/{marketId}` 是独立订阅。Rust 策略使用标准 Native 方法和回调：

```rust,ignore
self.subscribe_book_depth(yes_id, BookType::L2_MBP, None,
    Some(ClientId::from("PREDICT")), false, None);
self.subscribe_trades(yes_id, Some(ClientId::from("PREDICT")), None);
// Implement on_book_depth(&OrderBookDepth) and on_trade(&TradeTick).
```

当应由 Native 维护缓存订单簿时，使用 `managed=true`。策略拥有的订阅在录制器轮换后仍会保留，直到策略释放它们。重连会协调独立的订单簿和成交关注项。最后一个所有者移除后，会清除保留的订单簿来源状态。同一工具上的深度限制必须一致。所有权、部分接受和发送调度参阅[实时适配器契约](../developer_guide/realtime-adapters.md)。

## 成交转换

相对于所订阅结果，taker 决定主动方方向。每个 maker 分配都会按其成交价格和总数量生成一个 tick；不会再次录制 taker 总量，也不会用它替代各 maker 价格。

| Taker | YES 价格 | YES 主动方 |
| --- | --- | --- |
| YES Bid | p | Buy |
| YES Ask | p | Sell |
| NO Bid | 1-p | Sell |
| NO Ask | 1-p | Buy |

已撮合的 `COMPLEMENTARY`、`SPLIT` 和 `MERGE` 事件属于成交。独立的钱包 split 或 merge 不是公开成交。发布前应验证市场身份、结果、方向、价格、正数量和 maker 分配总量。

将价格和数量字符串解码为 18 位小数整数。先对价格取补，再截断到目录兼容的固定精度（默认高精度功能下为 16）。截断为零的正数量会被拒绝。Native `defi` 数量可在内存中保留 18 位小数，但这并不意味着标准市场数据目录支持超过其固定标度的精度。执行费用和库存遵循各自独立的精确原子单位契约。

`ts_event` 是以纳秒表示的交易场所 `tsMs`；`ts_init` 是本地摄取时间。交易场所时间戳之间的间隔衡量来源节奏，而非网络延迟。数据流不提供交易场所撮合 ID：生成的 TradeId 是本地 UUID，外观相同但彼此独立的成交都会保留，重连不提供无损重放或恰好一次保证。

## DST 边界处的滚动窗口

标题省略年份，并使用纽约本地时间。发现过程会在转换时钟时间前推断最近的日历日期，因此 DST 解析失败不会把 2026 年市场变成 2027 年市场。对于滚动 epoch 类别，slug 的 UTC 起点和配置的经过时间间隔可区分秋季转换时两次出现的凌晨 1 点，包括 `1:55AM-1AM` 这样的范围。不存在的春季前跳时钟时间会被拒绝。

解析后的窗口还提供工具激活和到期时间；缺少 UTC 上下文时，工具提供者不会重新解析滚动市场。独立标题解析仍然严格。没有 UTC 类别身份的搜索结果无法区分重复标题，因此会重试。未来发现会按配置的重试节奏或其起点重新检查，以较早者为准；活跃市场仍会在结束时刷新。所有六个选择器都会在后继市场的第一个订单簿快照后独立提交轮换。

## 自定义订阅身份冲突

一个市场在一次会话中只能有一个自定义快照输出身份。冲突的显式身份和滚动身份会被异步拒绝，且不会替换现有所有者。重试其他身份前，请释放原始自定义身份。Native 报价、深度和成交所有者仍相互独立。等价的滚动选择器订阅会保留不同所有者；移除其中一个不会停止另一个。

## 验证

回环 `quote_rollover` 集成测试使用真实 Rust Strategy、LiveNode、录制 actor 和目录。它覆盖两种 WS 传输、启用快照和仅 Native 的录制、两个有数据的市场，以及独立的旧市场所有者。深度价格和数量会与来源帧比较；关闭后会读回 Native 文件。`capture_rollover` 测试保留旧版仅快照录制覆盖。参阅[验证](../reference/predict-validation.md)。

跨越共享 5m/15m 边界的完整六选择器仅 Native 录制，可使用 Native 目录读取器离线检查：

```bash
PREDICT_PROBE_CATALOG=/absolute/path/to/catalog \
  ./scripts/cargo.sh test -p nautilus-predict --test catalog_readback \
  native_six_selectors_roll_and_read_back -- --ignored --nocapture
```

该检查会验证每个选择器的两个窗口、来源时间戳顺序、轮换顺序、工具定义和 Native TradeTick 读回。清淡市场不一定产生成交。它不需要网络访问或凭据。

## 4 CPU / 8 GiB 录制器

组合配置保留全部六个 Predict 选择器，以及 BTC/ETH/BNB Spot SBE L2 和成交。其队列和缓冲限制按系列应用，而非应用于进程总 RSS。深度快照使用独立的 512 行配置；增量 L2 保留较大的行组。不会通过来源采样或深度截断来减少资源使用。

使用通过 `venue-predict,venue-binance` 构建的 release 二进制文件。优先将预构建包部署到录制器；构建 Rust 依赖图有独立的内存需求。录制器在 `127.0.0.1:9898` 暴露指标。

对于 4 核主机，先使用现有 Native 运行时控制，而不是引入第二套线程池配置：

```bash
CAPTURE_FEATURES=venue-predict,venue-binance CARGO_BUILD_JOBS=2 \
  make build-release-capture
NAUTILUS_WORKER_THREADS=2 TOKIO_WORKER_THREADS=2 \
  ./scripts/run-capture-service.sh \
  --config examples/capture.predict-crypto-updown.toml --prebuilt
```

这些是起始值，不是 CPU 或 RSS 限制。四个已启用的持久化系列各有自己的工作线程。保持 `dropped_items_total=0`，观察 `queued_bytes` 和 RSS，并在更改并发度前检查队列是否持续增长。组合配置按系列声明摄取预算：

| 系列 | 消息槽位 | 估算字节数 |
| --- | ---: | ---: |
| Binance L2 增量 | 32,768 | 64 MiB |
| Predict 深度 | 8,192 | 32 MiB |
| 所有 TradeTick | 32,768 | 32 MiB |
| 定义 | 1,024 | 4 MiB |

这些是首次服务器录制的临时预算。编辑 `[output.queues.<family>]` 以调优 `capacity` 和 `max_bytes`，然后正常重启。有效限制会作为每系列指标中的 `queue_capacity` 和 `queue_max_bytes` 显示。这些覆盖仅影响摄取，不影响分区缓冲区、刷新间隔或行组大小。没有覆盖项的配置保留原有后备限制。优先级和字段名参阅[队列配置](../developer_guide/realtime-adapters.md#configuring-family-ingress-budgets)。

参考配置每两秒刷新分区缓冲区，每十秒定期 fsync 已发出的字节。这些是独立的工作线程截止时间。降低 fsync 频率可减少周期性磁盘停顿，而无需采样或更改刷新间隔；但无法保证队列能容纳一次长时间停顿。完成封存会同步其 footer。在 footer 写入前突然退出仍可能丢失活跃 part，因此十秒 fsync 并不意味着十秒的数据丢失上限。

使用 `peak_queued_items` 和 `peak_queued_bytes` 查看五秒抓取间隔之间的突发。聚合高水位标记会汇总各系列最大值，而这些最大值可能发生在不同时刻。保留 `fail_fast`；队列已满时会拒绝新条目，并将本次运行标记为存在缺口。它会保留较早接纳的观测值，并将后续数据作为新的重放窗口继续录制。

轮换和每小时封存命令与数据一起排队。写入器会在处理新 part 的检查点或后续行之前关闭旧 part，而不会阻塞 Native 接收线程。短暂磁盘停顿可由队列容量吸收；持续过载和不支持重放的数据流无法保证无缺口录制。

选择回测区间前，请检查 `metadata/capture_quality.jsonl`。每次运行都有唯一 ID、初始 `in_progress` 记录和终态 `completed` 或 `failed` 记录，并在故障计数器变化时增加观测记录。普通队列和文件故障不会停止节点：后续数据会继续录制，而质量历史会保留缺口。缺少终态记录表示未完成/未知。操作员请求停止后，已知缺口或不完整关闭即使禁用了 HTTP 指标也会产生失败的 CLI 结果。对于普通质量缺口，`/health` 仍可用；工作线程不可用时返回 503，同时请求 Native 关闭。现有 systemd 辅助工具对这种致命情况使用 `Restart=on-failure` 和 30 秒重启延迟。`completed` 仅证明观测到的本地接纳和持久化，不证明启动或重连期间交易场所覆盖从未中断。

失败的 Arrow appender 会被隔离为 `.parquet.failed`，后续批次打开新 part。它们不会出现在普通目录查询中。工具定义会从 Native 缓存重试。Binance L2 在已知本地缺口后，会在新分段中以完整托管订单簿检查点恢复。检查点可恢复后续订单簿状态，但无法重建缺失更新。选择回测窗口时，请保留缺口观测记录和失败文件。

对于 `x..A + gap + C..y`，请使用全新的引擎、策略、账户和订单簿运行两个独立回测。L2 使用 `catalog_capture_core::read_book_replay_windows`，其他输入使用 `read_replay_windows::<TradeTick>` / `::<OrderBookDepth>`。检查 L2 窗口的 `has_book_baseline()`，并按各自初始化/预热对齐所有必需数据流。失败的录制运行不会丢弃其中的良好窗口。同一健康窗口内的每小时文件仍属于一个连续实验；标记的初始化前缀会被跳过，但在保留后需要从重放起点初始化时除外。原始 Native 目录查询会忽略这些边界和前缀。参阅[重放策略](../developer_guide/realtime-adapters.md#faithful-replay-across-file-boundaries)。

每天 3–4 GB 的磁盘使用量可轻松容纳于 80 GB SSD，并留有充足操作空间。保留策略应只删除已关闭且较旧的市场数据 Parquet 文件。保留工具分区和元数据：Binance 定义可能仅在启动时写入。封存/关闭前，保留当前 `.part` 文件及其父目录；写入器活跃时取消链接可能丢失当前分段。冒烟清理辅助工具不是保留任务。

有关队列、Arrow 和 Native 缓存边界以及其余恢复限制，请参阅[录制资源所有权](../developer_guide/realtime-adapters.md#capture-resource-ownership)。
