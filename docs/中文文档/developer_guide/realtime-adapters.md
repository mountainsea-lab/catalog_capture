# 实时适配器契约

适配器实现 Native 数据客户端契约，并拥有交易场所协议状态。策略、采集 actor 和 Native 托管订单簿使用相同的类型化事件。在适配器内部完成规范化，在采集 actor 内部完成持久化。

直接写入 Parquet 是产品要求。封存文件必须可由 Native catalog 和回测路径直接读取，不得经过 Feather 暂存、提升或格式转换作业。在此约束内复用 Native 模型、编解码器和 catalog 约定；复用上游机制不能凌驾于此要求之上。

## 实时/回测一致性：验收契约

首要要求是为同一个 Rust 策略提供可重放的观测流，而不只是 catalog 能解码，或订单簿最终档位相同。在健康区间内，保留 instrument identity、结果规范化、价格、数量、标志、序列号、源/摄取时间戳以及消息边界。重放还必须使用兼容的订阅、报价推导和 universe 时间安排。匹配结果仍取决于模拟的延迟、队列、流动性和费用模型；仅有相同数据无法证明真实成交与模拟成交完全一致。

以下三种恢复职责必须保持区分：

| 边界 | 权威方 | 成功恢复所能证明的内容 |
| --- | --- | --- |
| Venue WS / 序列缺口 | Venue adapter 和 Native BookSync/BookRecovery | 新的 venue 基线衔接已缓冲的源 diff；可以恢复发布 |
| 本地采集准入或 I/O 缺口 | Recorder 的分区连续性和质量记录 | 后续数据可以存储；已观测到的缺失事件仍然缺失 |
| 重放初始化 | Replay loader 和已标识的基线 | 新重放从可重建的订单簿开始；先前策略状态不会恢复 |

Binance Spot SBE 已使用上游 `book/sync.rs` 跟踪器。它启动 WS diff 流、缓冲更新、获取节流后的 REST 快照（当前 Spot adapter 请求 5,000 个档位）、抑制已覆盖更新、使用 `U/u` 验证衔接，并在已接受的缓冲 diff 之前发布快照。重连会重置源同步。`book/recovery.rs` 使用 Native 重试、超时、取消和快照节流原语。Recorder 不得执行第二次 venue 恢复，也不得仅根据最终的 `sequence + 1` 推断 Spot 连续性。Predict 的完整 `OrderBookDepth` 观测是替换快照；每个获准的 depth 观测都已经包含该视图的基线。

记录契约使用标准 Native Parquet 行以及用于本地连续性和初始化的 schema metadata。它不引入暂存格式或转换。

- 保留源字段和发布 FIFO 顺序。L2 writer 不再过滤已覆盖的源序列，也不再推进源 `ts_init`。`ts_init` 下降本身不构成采集故障：REST 基线可能先于更早收到的缓冲 diff 发布。原始行保留发布顺序和原始时间戳（segment 模式）。
- 小时级托管订单簿快照以带标记的初始化前缀保留在下一个物理文件中。这使每日清理后保留的小时数据仍可用。窗口读取器会跳过中间前缀；完整连续重放只会看到原始源帧。保留期开始后的重放可能需要一个显式初始化帧，并在评估策略前进行预热。
- 本地准入失败会排入有序 gap control，即使数据容量已耗尽也如此。写入、封存或同步失败会终止受影响的连续性范围。进程重启和源 L2 重新初始化也会启动新的窗口 identity。质量日志仍是独立证据；一次失败运行可能包含多个各自可用的窗口。
- 在作为 BacktestEngine 输入之前，扁平的 `OrderBookDelta` 行会使用 `F_LAST` 还原为 Native `OrderBookDeltas`。Native matching 在 DataEngine 之前运行，因此只在 DataEngine 内缓冲无法确保 matching 看到原始帧。
- `x..A + gap + C..y` 表示两次实验。为每个窗口分别新建 BacktestEngine、策略、账户和订单簿。恢复后的订单簿不会恢复缺失的成交、指标或之前策略的状态。

通过一个 Rust 策略分别经由 LiveNode 的 Native DataEngine 和 Parquet 读回后真实的 Native BacktestEngine 驱动，验证了实现。该测试会比较普通封存期间增量 L2/成交以及 runtime-depth snapshots/成交（包括超过十个档位）的 Native callback payload、顺序、数量、决策和 matching-input 迭代次数。Native codec 会规范化 Clear 行上的占位精度；此处比较的是 Native model equality，而不是 JSON 格式完全相同。另一项测试为 gap 两侧分别启动独立 engine 和策略，并检查其观测计数器从零重新开始。这些测试使用注入的市场数据且不下单；它们不能证明 venue 延迟、模拟成交等价性或完整的多 feed 顺序。

调用方必须落实以下限制：

- 普通 Native catalog 查询会解码文件，但忽略采集连续性和初始化 metadata。此契约应使用下述窗口感知入口；串接原始 catalog 行可能引入 checkpoint 或跨越缺失历史。
- 仅使用 Native 的 Predict 记录不会保留 selector 的自定义 control 流。需要选择时间的策略必须使用共享 universe provider 或记录 selection events。加载未来 instrument 定义不得引入 selection lookahead。仅记录 YES 无法提供 NO/报价流。
- 本地窗口 identity 描述 recorder 连续性，不证明每笔 venue execution 都完整。成交重连/启动覆盖范围仍需要外部可用性证据。窗口读取器可检测中间 segment ordinal 缺失，但无法检测最后一个文件已被删除。应保留质量和运行历史。
- 每个 instrument/family 内会保留相同时间戳下的顺序。没有跨 family worker 的已记录全局到达序号；多 feed 策略需要声明 tie policy 并单独进行 parity check。

## 持久性与资源解读

只有在 footer/close 和 seal 成功后，直接 Parquet sink 才成为可查询的 catalog 文件。对打开文件执行 fsync 并不等于 Parquet commit。孤立文件恢复测试证明已完成的 row group 可以写入磁盘并 fsync，但未关闭文件仍无法由当前 reader 恢复。现有成功的孤立文件测试会在留下 `.part` 前关闭 writer；它们覆盖重命名前中断，而非任意进程死亡。因此，`sync_interval_ms=2000` 不代表两秒恢复点。突然故障可能影响当前尚未封存的 Binance 小时文件或 Predict market segment。

队列排空、内存 flush、row-group 输出和文件封存是不同操作：

| 操作 | 触发条件 | 效果 |
| --- | --- | --- |
| Drain ingress | Worker 在获准工作到达时唤醒 | 将有界队列批次移交 worker；不会等待 seal 截止时间 |
| Flush partition buffers | Family 行数阈值、字节预算或时间间隔 | 将缓冲记录交给 Arrow writer |
| Emit row groups | Writer 行数/编码字节目标或显式 close | 写入分组；不完整分组可能留在 encoder 中 |
| Seal file | 轮换、退役、容量滚动或关闭 | 完成 footer 并发布 Parquet 文件 |

按小时封存不代表分区缓冲区有一小时未 flush。当前配置按阈值和两秒间隔 flush，并按项目数量和估算字节数限制 ingress。队列增长取决于到达率与 worker 服务率，包括编码、写入、fsync 和 seal 停顿。缩短封存间隔是崩溃暴露/文件数量决策，不是突发容量修复；它可能增加 writer 竞争。encoder 在队列和分区估算之外还有自身内存开销。批处理会保留所有获准事件；两秒 flush 间隔不会把源流重采样为每两秒一个事件。

持久性改进必须继续使用直接 Parquet。评估对完整 Parquet part 进行有界的时间/大小封存，同时保留现有 Native schema 和 catalog 布局。选择更短间隔前，应测量文件数量、压缩、编码和封存延迟。物理文件轮换不得创建合成市场事件。仅仅更频繁地 flush row group 无法解决 footer 缺失问题。应分别说明进程崩溃和断电保证，包括适用的文件与目录同步步骤；内存队列或未关闭的 part 都不是已提交的 catalog 文件。本设计说明没有实现或证明更严格的崩溃丢失界限。

4 CPU / 8 GiB 合并配置是合理的初始吞吐预算：

| 设置 | 解读 |
| --- | --- |
| 按 family 设置明确的 ingress 限制 | L2 32,768 / 64 MiB；Depth 8,192 / 32 MiB；trades 32,768 / 32 MiB；definitions 1,024 / 4 MiB |
| 每个 partition 8 MiB / partition 总计 64 MiB | 与 ingress 和 worker 在途批次分开计算 |
| Depth 512 行 / incremental L2 20,000 行 | 编码/压缩目标，不是持久性截止时间 |
| 两秒 flush / 十秒周期性 fsync | 独立截止时间；减少周期性 sync 请求，两者都不会提交 Parquet footer |
| 每小时封存，Predict 退役封存 | 关闭文件；初始化前缀不计入连续重放 |
| Snappy，且每个 async runtime 两个线程 | 配合预构建部署的合适起始设置；应验证满载竞争 |

这四个 family 的配置队列 payload 预算总计为 132 MiB。队列和 worker 持有的批次合计可达 264 MiB，此外还有当前估算为 216 MiB 的分区缓冲区。Encoder、队列分配、Native books/ingress 和 allocator 开销均为额外开销。1 GiB 启动警告预算不是进程内存上限。编码后的 8 MiB row-group 目标也不是 8 MiB encoder 内存限制。

按 family 使用 `min(queue_entries / peak_messages_per_second, queue_bytes / peak_payload_bytes_per_second)` 估算突发余量。举例来说，在 writer 停滞时，5,000 条消息/秒、每条消息 4 KiB，约 3.3 秒就会耗尽 64 MiB 预算，此时尚未用完全部 32,768 个槽位。这不是测得的 Binance 速率。每日压缩磁盘用量 3–4 GB 无法证明峰值输入速率或最坏写入停顿。完整 SBE 测量前保持当前吞吐限制；增加缓冲区无法修复持续较慢的 writer，也无法解决未定义的持久性/重放契约。

验收证据必须在 LiveNode 和 BacktestEngine 中使用相同策略：比较健康窗口、普通文件边界和市场轮换期间的完整 callback 字段/数量/顺序及决策；分别测试同时间戳批次、L2 gap 和初始化。测试 footer 前、close 期间以及 rename 前后的真实进程中断。现有 catalog 读回、最终订单簿相等以及仅录制较短 Predict 数据都很有用，但不能替代这些契约，也不能替代多日全范围服务器 soak。

## 记录与重放策略

保持完整记录范围、直接 Parquet 格式、Snappy、family row group、分区缓冲区和每小时封存计划。合并的 Predict/Binance 配置使用临时 ingress 预算：L2 32,768 项 / 64 MiB；Depth 8,192 / 32 MiB；trades 32,768 / 32 MiB；definitions 1,024 / 4 MiB。这些是可调的停顿预算，不是实测峰值速率保证。

Predict 配置保留 `flush_interval_ms = 2000`，并使用 `sync_interval_ms = 10000`。与每两秒进行周期性 sync 相比，稳定调度时该设置会使周期性 sync 次数降为五分之一。它不会减少源观测，也不会延迟独立的缓冲区 flush。Seal 仍会同步已完成的 footer。此更改减少了遇到存储停顿的机会；它无法防止一次足够长的停顿导致溢出。受控 worker 测试在两个间隔下阻塞 sync 操作，并证明发生拒收后仍会继续记录。这是正确性测试，不是 SSD 吞吐测试。

进一步调参需要在目标 4 CPU / 8 GiB 主机上，使用六个 Predict selector 和三标的 Binance SBE 执行发布运行。测量轮换和封存期间各 family 的峰值项目/字节数、最老排队数据的年龄、在途负载、操作时长和 Linux RSS。应先优化测得的瓶颈，再扩大队列。每日压缩数据量无法证明突发余量。在没有源重放的情况下，有限队列无法在任意磁盘中断期间保留所有观测。

崩溃暴露是独立决策：吞吐测量期间保持每小时封存，然后根据可接受的数据损失、close 延迟、压缩率和文件数量评估更短的完整文件间隔。不引入 WAL 或 Feather 暂存。Footer 之后的文件 sync 和 Unix 目录 sync 已实现；footer 之前的突然故障仍可能导致整个活动 part 丢失。全范围多日 soak 和主机断电测试仍未完成。

### 跨文件边界的忠实重放

`catalog_capture_core::replay` 是现有 Native catalog 的轻量消费者。它通过 Native `ParquetDataCatalog` 发现已封存文件，使用 Native Arrow codec 解码并保留物理行顺序。不涉及其他市场数据模型、格式转换或回测引擎。

每个标准 market segment 都带有以下 schema metadata key：

| Key | 含义 |
| --- | --- |
| `capture_contract` | `native_frames_v1` |
| `capture_window_id` | 本地 partition 连续性 identity |
| `capture_segment_index` | 该 window 内的序号；非空 seal 成功后递增 |
| `capture_initialization_rows` | 为本地订单簿初始化保留的前缀行数 |

普通小时 seal 会保留 identity 并递增序号。本地 gap、partition 退役、源 L2 snapshot 重新初始化或新进程启动都会创建新的 identity。中间序号缺失时会产生不同窗口，而不会悄然拼接剩余文件。相同时间戳的文件范围通过 Native 文件名解析器的字母数字后缀共存；发布过程不会覆盖其他已封存文件。缺少此契约的旧文件仍可由 Native 读取，但 window-aware reader 会拒绝它们。

`read_replay_windows::<TradeTick>` 和 `read_replay_windows::<OrderBookDepth>` 返回彼此独立的观测窗口。`read_book_replay_windows` 还会还原 `F_LAST` 帧，并在从历史中途开始时提供可用的带标记基线。将 L2 window 放入新 engine 前，调用 `has_book_baseline()`；没有锚定基线的部分窗口可以检查，但不得当作已初始化 L2 使用。对于位于最初排队 delta 之前的保留前缀，使用其精确序列/事件锚点，仅省略该合成基线所覆盖的启动历史。磁盘上的源行保持不变。若无法建立锚点，reader 不会自行编造。

每个返回的 window 都是一次单独实验。概念上：

```rust,ignore
let windows = read_book_replay_windows(catalog_root, instrument_id)?;
for window in windows {
    anyhow::ensure!(window.has_book_baseline(), "missing L2 baseline");
    // Construct a fresh Native BacktestEngine and strategy here.
    // Configure venue/instruments, initialize, then add this window's
    // Data::BookDeltas frames and the aligned trades/depth. Run and dispose.
    // Never append another window to the same strategy state.
}
```

`common_replay_ranges` 会求出所有必需 feed 的观测范围交集，不会跨 gap 边界合并。它是保守的行范围交集，不是 venue 可用性认证，也不是 warmup loader。为每次生成的实验提供初始化和 warmup；不得让持仓、指标或订单跨越缺失区间。当前读取会将一个 instrument 的本地窗口全部载入内存，每次打开一个文件；这不是流式回测 API。

回归测试覆盖相同时间但不同的源消息、物理封存、第一个文件的保留、中间文件缺失、重复 FIFO 准入 gap、格式错误的 `F_LAST`，以及 gap 后相互独立的 Native engine。普通重放会跳过每小时前缀；保留数据后的新重放仅在其初始化边界使用前缀。普通 Native catalog 查询不会应用此策略。

### 缓冲恢复与显式研究起点

Native Binance 同步会先发布已接受的 REST snapshot，再发布用于衔接的缓冲 diff。Snapshot 获取可能在这些 diff 收到之后才完成，因此其原始 `ts_init` 值不一定按发布顺序递增。这并不表示 venue 序列 gap 或时钟故障。

原始采集和 `read_replay_windows` 会跨物理封存保留该顺序，不会重写时间戳、对源数据排序或合成连续性中断。窗口时间边界取观测到的时间戳最小值和最大值，而不是物理行的首尾时间戳。源重新初始化和已知记录 gap 仍保留各自独立的窗口边界。

Native BacktestEngine 会按重放时间排序。因此，`read_book_replay_windows` 遇到非单调重放输入时会拒绝该输入，但不会丢弃原始采集数据。可在恢复后明确指定研究起点，并使用 `read_book_replay_windows_in_range(root, instrument, start, end)`，同时执行所需的 warmup/可用性检查。Loader 会按发布顺序将之前的源前缀应用于 Native `OrderBook`，并在 `start` 处输出一个派生的 `to_deltas` 初始化，随后输出未经更改的源帧。若前缀包含比 `start` 更新的数据，则会拒绝，以避免 lookahead。保留 checkpoint 的采集时间会在默认和范围重放中得到遵守。若仍有乱序后缀，也会拒绝；不会根据时间戳下降推断恢复完成。超出观测窗口的范围不会从该窗口产生实验。请求范围之外较晚的独立恢复不会使先前实验无效。若发布前缀包含比请求 end 更新的数据，则会拒绝，而不会重新排序。

派生前缀建立的是订单簿状态，不是历史策略/指标状态。每次实验都从新策略开始，并采用其文档说明的 warmup policy。重建订单簿不能证明 bootstrap callback 数量/时间一致，也不能证明跨 feed 发布可用性。应独立验证所有必需输入。普通 Native catalog 和时间戳排序器不应用这些准入规则。

### 配置 family ingress 预算

`output.queues.<family>.capacity` 和 `.max_bytes` 可覆盖 family runtime 的 ingress 限制。两个字段可以分别省略。优先级如下：

- 项目数：family `capacity`，然后是 `output.queue_capacity`。
- 字节数：family `max_bytes`，然后是 `output.queue_max_bytes`，最后是旧版 `output.max_total_buffer_bytes` fallback。

`max_total_buffer_bytes` 仍限制分区缓冲区总量；队列覆盖不会更改它、`max_buffer_bytes`、row group、计时器或其他 family。未知 family 名称/字段和明确为零的覆盖值都会被拒绝。设置在构建 worker 时生效，因此需要编辑 TOML 并平稳重启才能更改。`queue_capacity` 和 `queue_max_bytes` gauges 会显示每个 family 的有效限制。总计值会累加 runtime 限制；总计值和每 family 数值都不限制 RSS。

```toml
[output.queues.book_deltas]
capacity = 32768
max_bytes = 67108864

[output.queues.book_depth]
capacity = 8192
max_bytes = 33554432

[output.queues.trades]
capacity = 32768
max_bytes = 33554432

[output.queues.instruments]
capacity = 1024
max_bytes = 4194304
```

Key 名称遵循 `CaptureFlushFamily`。未指定的 family 保留 fallback 限制。每个独立的自定义 selector writer 都会获得配置的 `custom_data` 预算；该设置按 worker 计算，不是进程共享额度。提供的仅 Native Predict 配置不会启用这些自定义 writer。

### Pipeline 观测与分区故障

Native callback 只负责准入工作。单调递增的入队时间戳会随每个 FIFO 条目传递；worker 仍会以常数时间交换可复用的队列缓冲区。Flush 和 fsync 现在使用独立的绝对截止时间：`flush_interval_ms` 控制分区 flush，正值 `sync_interval_ms` 控制周期性 sync。零会禁用周期性 sync，但不会禁用 flush。截止时间会在 worker 批次之间检查，因此阻塞操作或长批次可能延迟执行；这些间隔不是严格延迟上限。Predict 配置使用两秒 flush 和十秒周期性 sync。此前 segment 模式会将 interval flush 与 sync 设置耦合。
以下观测会按 family 出现在 JSON 和 Prometheus 中：

| 观测项 | 解读 |
| --- | --- |
| `oldest_queued_seconds` | 仍在 ingress 中等待的最旧条目的年龄；队列为空时为零 |
| `in_flight_items` / `in_flight_bytes` | 整个已 drain 批次，直到处理完成；项目数包括任何 seal 条目 |
| `worker_busy_seconds` | 自当前 worker iteration 开始以来的时间，包括被阻塞的写入或 control 操作 |
| `active_writers` | 最近一次已完成 worker iteration 中打开的 segment 文件数；与缓冲分区数不同 |
| `operation_seconds_{count,sum,max}` | 操作标签 `queue_wait`、`sink_write`、`sink_sync` 或 `sink_seal` |

每个条目开始处理时会观测 queue-wait 时间，包括在 worker 批次中的等待时间。Sink-write 时间包括转换和 Arrow append；后续 sync 和 seal 会分别测量。Seal 计时不包括此前的分区缓冲区 flush，该操作计入 sink-write 观测。这些是包含操作耗时的测量，不是仅 CPU 计时，也不是持久性承诺。跨 family 的负载/计数/总量会求和，时间最大值取最大值；使用每 family 标签定位瓶颈。仅凭排队字节数为零无法证明编码或写入已追上。

每个 family 都在准入、writer 和独立 observer 之间共享有界 `FailureTracker`。其容量为 `max_active_partitions` 条记录（至少一条），同一 partition/operation 的连续失败会合并。Generation cursor 让恢复流程可观察变更，而不必克隆 metrics 或消耗 journal 的视图。对于 `drop_oldest`，准入会记录实际被逐出的 partition；对于 `fail_fast`/`drop_newest`，则记录被拒绝的 partition。该历史使用单独的短临界区，不会因数据队列已满而被拒绝。其锁内不会执行网络或文件系统 I/O。

写入和定向 seal 失败保留 partition 范围。通过现有 sink interface，Sync 或 whole-family seal 失败的范围未知，因此会保守地使该 family 的恢复状态失效。如果历史记录被逐出，`evicted_through` 会让较旧 reader 使用相同的保守 fallback。此有界历史既不是 WAL，也不是有序 commit acknowledgment。它本身无法确定安全的区间端点。可用时，event-time 范围是故障观测，不代表该范围内每个事件都已丢失。

即使 worker 尚未完成发布其批次计数器，每 family 的失败 generation 和保留记录也会纳入 quality JSONL 观测。结构化 fault 一经观测，metrics 就会立即暴露记录失败。健康准入和后续写入会继续；worker 不可用时的重启策略不变。按 partition 记录的历史无法保证恢复 journal 采样之间被逐出的事件；逐出标记和失败运行仍是存在不确定性的证据。仍须遵守上文所述的严格重放门槛。

## 状态归属

| 状态 | 所有者 | 含义 |
| --- | --- | --- |
| Actor/strategy interests | Native DataEngine | 逻辑订阅和共享 consumer 所有权 |
| 同步接受状态 | Native DataClientAdapter | adapter 接受的成员，与 venue ACK 无关 |
| 期望 topic 和远端确认 | Venue session | 物理流共享和重连协调 |
| 已接受的源订单簿 | Venue session | 源顺序以及当前连接的初始化 snapshot |
| 托管订单簿和 callbacks | Native data processing | 已应用状态及订阅者可见的事件 |

已排队命令代表工作已被接受，并不证明 venue 已订阅或订单簿已就绪。批量 instrument 操作使用 Native `execute_instrument_subscriptions` 和 `SubscriptionError`。产生效果前验证整个命令的选项；在 callback 内验证每个成员，失败后继续，并准确报告已接受的成员。取消订阅和 instrument-definition 更新也应用相同契约。单个成员失败不得回滚已接受成员，也不得阻塞后续有效成员。

在等待 transport 前先提交期望状态。取消订阅一旦被接受并处理，远端移除失败就不得恢复其本地 owner。保留其他 owner；重连时只恢复剩余的期望 topic。保留 Native 对保留意图与已接受 client subscriptions 的区分。

## Predict 订单簿初始化

每个由物理所有权管理的 orderbook market 保留一份源状态：

- 源时间戳 watermark；
- 可选的完整 snapshot，可在此连接上用于初始化。

较旧帧不能替换 Native 源状态。相同时间戳可以包含不同档位，仍可获准。空订单簿是有效的替换内容。初始化新的 Native stream 时保留源 `ts_event` 和摄取 `ts_init`。这是源数据保留，不代表 Native 已应用某个特定事件。

在 generation failure 或重连时，使初始化 snapshot 失效，同时保留其顺序 watermark。较晚加入的 depth owner 也会检查 Native connection activity 和 epoch，因此在处理 `RECONNECTED` 之前发生的 outage 不会用前一连接的数据初始化。下一个符合条件的当前 epoch 帧会恢复初始化就绪状态。最后一个 book owner 释放时会移除整个状态；reset 和 disposal 时则随 session 一同释放。没有 owner 的帧和过期 epoch 帧不能重新填充状态。YES/NO depth 和 quote views 共享源顺序，而不是由每个 consumer 独立重建。

原始自定义 snapshot delivery 保持其记录契约。TradeTick 是独立 stream，不得使用订单簿 watermark 作为过滤条件。加入共享 Native subscription 的 consumer 会继续收到后续发布；此缓存不会增加按策略历史重放。

## 保持 WebSocket 分发响应及时

每个 session 仍是协议状态的唯一 writer。将订阅发送 futures 与入站帧、取消和健康检查一起轮询，而不是在主接收分支内等待网络进展。适用时复用 Native transport、epoch ownership、速率限制、SubscriptionState 和 TaskGroup。

同时只保留一个进行中的订阅写入。订阅 lane 为空之前，将命令和 Predict discovery 结果留在其有界 ingress 队列中。重连重放对每个期望的物理 topic 只包含一个 request；Predict snapshot confirmation 可能为保留的 handover 增加 release。因此，待处理工作受已注册 interests 和一个已准入命令限制，而不会成为持续 drain 的命令队列。不得生成 detached writer 或为每个 topic 创建一个 task。保留命令顺序、heartbeat 进展和各 venue 确认规则。
使用 Native `send_text_on_connection` 绑定发送，并将完成结果同时与观测到的 session epoch 及 transport 当前 epoch 比较。应用 heartbeat 使用独立的单个在途 control future，不会等待订阅配额。丢弃过期的完成结果。重连时协调当前期望状态；不得盲目重放旧 unsubscribe 或同一连接上状态不确定的写入。数据订阅恢复独立于 execution-command 恢复，且不授权重新提交状态未知的订单。

## 实现与证据

| 边界 | 实现 | 回归测试覆盖 |
| --- | --- | --- |
| Native batch 准入 | Predict `data/lifecycle.rs`；Extended 和 Lighter Binary `data.rs` | 完全占用/关闭的队列、无效的中间成员、Native subscription-set 重试及全局拒绝 |
| Predict 期望所有权和源生命周期 | `data/runtime.rs`、`data/dispatch.rs` | 已接受 release 后出现真实终态写入失败；共享和最后一个 owner；空/相同/较旧订单簿；较晚结果和真实重连 |
| 公开发送调度 | 每个 venue 的 WS session | Native Lighter 配额耗尽时，数据、heartbeat 和取消仍可推进；ingress 有界；两种 transport backend |
| 策略和记录 | Predict `quote_rollover` 和可选的 `catalog_readback` tests | Rust Strategy depth/trade callbacks、共享物理流、采集轮换及 Native catalog 读回 |
| 采集 worker 调度和负载 | Core `background.rs`、`metrics.rs`、`metrics_export.rs` | 独立的真实 worker flush/sync 截止时间、禁用 sync、writer 停滞时的负载/年龄、单调等待计时、JSON 和 Prometheus 观测 |
| 分区故障通知 | Core `failures.rs`、`runtime.rs`；capture actor | 被拒绝和逐出的范围、有界历史和保守逐出处理、写入/control faults，以及通过 Native catalog 读回保留的无关 L2 deltas |
| 重放连续性和初始化 | Core `replay.rs`、segment metadata、FIFO gap controls | 重复准入 gap、有界逐出 control、同时间帧、文件缺失、保留数据及缓存超前初始化 |
| Native 策略 parity | Runtime adapter `tests/replay_windows.rs` | L2/成交和完整 depth/成交在 LiveNode 与 BacktestEngine 间的 callback/决策和迭代 parity；gap 后彼此独立的 engine |

测试通过仅用于测试的生产发送 lane driver 推进私有 session；公开集成测试运行真实 session loop。历史合成采集保持不变；断言会明确迁移先前的 cancelled-owner policy。配额等待测试在原先阻塞式接收 loop 下会失败。其截止时间是正确性检查，不是主网延迟基准，也不表示 venue 更新频率发生变化。

## 采集资源所有权

记录准入和轮换必须保持以下额外不变量：

对于无人值守记录，质量失败与记录能力丧失是不同状态。被拒绝条目或失败批次会记录 gap，并继续处理后续输入。它不得停止其他 market 或取消未来计时器。只有 worker 已退出/损坏时，才请求 Native system shutdown 以重启服务。生命周期质量计数器一旦置位就会保留；后续成功不会抹去 gap。失败的 Arrow appender 会在下一批次前从活动状态中退役，不确定的 part 不会进入普通 catalog 查询。一个 partition 失败时，仍会尝试 flush/seal 所有 partition。增量 L2 出现 gap 后，应在新的 segment 中通过托管订单簿 checkpoint 恢复该 instrument。

- 数据和 seal 命令共享一个有界 FIFO。Seal 会先 flush 所有前置数据，然后才允许后续数据或 L2 checkpoint 打开下一个 part。将 seal 入队不会让 Native 线程等待编码或磁盘 I/O。
- 短暂 writer 停滞由现有的字节限制队列吸收。保持 `fail_fast`；不得逐出研究数据、合并 full-depth observations，也不得阻塞 event loop 等待容量。增加槽位有助于容纳小消息突发；字节限制仍然生效。持续输入速率高于磁盘吞吐能力时，若 feed 不支持重放，则有限内存无法保证无损。
- 在 metrics 抓取之间保留队列 high-water marks。每次准入或写入失败都会使干净的记录结果失效，即使后续写入成功也不例外。在有序关闭期间继续排空已接受数据。
- 仅在 worker 不可用时使用 Native `shutdown_system`。普通准入和文件错误不会中断后续记录。始终发布最终 metrics，包括 shutdown seal 失败时。独立于 HTTP export 持久化 quality；操作员请求停止后，存在已知 gap 的运行应返回失败的 CLI 结果。
- Quality 记录仅证明本地准入和持久化情况。它们不能证明 venue 在初次订阅、重连或进程死亡期间保持连续。
- Runtime destruction 会 drain 并 join 其 worker，包括仅部分构建的 actor 中的 worker。显式 shutdown 仍是返回写入错误的路径。

```mermaid
flowchart LR
    WS[Venue WS and epoch guard] --> Engine[Native DataEngine / Cache]
    Engine --> Bus[Native msgbus]
    Bus --> Strategy[Rust Strategy callbacks]
    Bus --> Actor[Capture actor: selection and partition routing]
    Actor --> Queue[Family queue: item and byte limits]
    Queue --> Buffer[Partition buffers]
    Buffer --> Arrow[Native codecs and Parquet row groups]
    Arrow --> Files[Sealed catalog files]
```

采集路径为 venue WS → Native DataEngine/cache/msgbus → capture actor → 有界 family queue → 分区缓冲区 → Native Arrow 编码 → Parquet parts。Adapter 拥有 venue 状态；actor 拥有记录选择；worker 拥有编码和文件。它们的队列、缓存和缓冲区生命周期各自独立。

对于 4 CPU / 8 GiB 上运行六个 selector 的 Predict 加三标的 Binance SBE 配置：

- 保留源频率、完整 depth 和每笔成交。使用 Snappy 和 Binance 每小时封存；Predict 在确认轮换后封存退役的 market partition。
- 为 full depth 单独配置 512 行 profile。Snapshot 包含许多档位；20,000 行 incremental L2 profile 不适用于这些大小可变的行。
- 每个 family queue 同时按项目数和估算 payload 字节数限制。Ingress 使用 family queue 覆盖项；`max_total_buffer_bytes` 仍是分区缓冲区上限，也是旧配置的 ingress fallback。已 drain 的 worker 批次可能额外持有一个 queue 预算。将 Parquet 的 `set_max_row_group_bytes` 与 `max_buffer_bytes` 配合使用，设置编码后 row-group 目标，同时保留行数限制。Encoder 开销、Native transport/engine 队列和 allocator 开销不包括在分区缓冲区估算中。
- 让 ingress admission/drop 计数器独立于 worker 进度，这样 flush 不会抹掉过载证据。为最终发布保留已 drain 的计数器；sink 输入行只计数一次，不要在文件封存时再次计数。除排队项目数外，也要导出排队字节数。
- 在启动估算中纳入滚动 depth、trades 和两种 outcome definition，以允许当前与后继 market 共存。估算值不是 RSS 上限。
- 只要仍有任何 native book/trade owner 需要动态 Predict definition，就保持其可用，即使其 selector 已退役。最后一个 owner 释放后，移除对应 registry entry；Native cache 退役是独立的 consumer 步骤。Venue-wide definition observer 并非精确 instrument owner，不得阻止所有过期 market 退役。
- 独立的采集主机只需要缓存最新 tick/bar。Native `save_market_data=false` 禁用数据库持久化，而不是内存历史。边界 checkpoint 仍可使用托管 L2 订单簿。策略主机保留其独立配置的 Native cache policy。

后台持久化队列是必需的，因为编码和文件 I/O 不得在 Native actor 线程上按 tick 执行。其批处理和分区方式属于采集策略，不能替代 Native subscription ownership 或 venue sequence recovery。应复用 Native model 类型、cache API、codec 和 catalog 布局。

仍具运行相关性的审查边界：

- Native instrument 写入可能返回相对于 catalog 的路径；现有文件字节计数器使用本地文件系统 metadata，可能低估这些文件。应使用文件系统磁盘用量进行保留期规划。路径/字节计数 parity 是单独的后续工作；instrument 行仍会持久化并可读回。
- Native depth subscriber-count API 包含 wildcard observer。混合 recorder/sandbox 主机在应用此退役策略前需要精确的 depth-owner 查询；独立采集主机没有 sandbox depth observer。
- Predict 配置如上所述按 family 声明 ingress 限制。槽位包含 FIFO seal 命令；命令不能逐出数据。即使数据容量已满，有序 gap control 仍有有界额外余量；只有在前一个 marker 后受影响的数据已获准时，marker 才会合并。Worker 会在锁内交换可复用队列缓冲区，然后在锁外编码。即使发生 fault，shutdown 仍会等待已准入数据和排队的 barrier。
- 每个采集 family 都会将 callback failure 保留为质量证据，并继续准入后续事件。即使没有更多市场数据，周期性检查也会检测不可用的 worker，且只有这种情况会请求 Native `shutdown_system`。CLI 会独立于 HTTP metrics 检查最终 writer 状态，并在记录最终停止时报告已知损失。无法在不确定写入之后安全地通用重放已消费批次。
- Predict trades 会在 snapshot 确认选择后订阅。Venue 不支持无损 WS 重放，因此不能宣称初始订阅和重连区间构成完整的 execution tape。预热需要单独设计 ownership 和 handover，不应让采集 flag 泄漏到 venue transport。
- 即使禁用了 snapshot 文件，完整自定义 snapshot 仍携带 selector control 信息。Actor selection 和 adapter source state 的 owner 不同；合并其 map 会破坏共享策略的所有权。


上游 Feather staging writer 也使用 FIFO data/control command 和专用 blocking worker。它的同步逐请求回复、Feather session 布局以及提升/恢复契约，与本 recorder 的直接、按 partition 封存的 Parquet catalog 不同。用该 sink 替换 recorder 会违反本项目的直接 Parquet 要求。此处保留 Native model、codec、catalog 路径、托管订单簿 checkpoint 和 shutdown command；仅保留采集专用的有界准入和 partition 生命周期。

CLI 会将 `in_progress`，随后 `completed` 或 `failed` 追加到 `metadata/capture_quality.jsonl`，以唯一 run ID 为键，并使用 Native run status 名称。每日清理时保留此历史。缺少终态记录表示运行未完成/状态未知。失败区间不会仅因为后续运行成功就成为干净的回测输入。这些记录描述本地 recorder 健康情况；不能证明 venue 交付了每笔 execution。Admission counters 统计项目/消息，而 flushed rows 统计 catalog 行；一条 L2 消息可能包含多行。不要将这些总数作为通用连续性测试进行比较。Native transport/engine ingress 也有自己的队列；仅凭采集队列为空，不能证明上游处理已追上。
每个 catalog root 只使用一个进程：启动时 orphan recovery 没有跨进程 writer lock 保护。并发 writer 协调属于单独契约。

对于长时间运行的进程，当 fault 计数器发生变化时就会追加 quality 观测，而不只是等进程退出。`/health` 是存活检查：普通质量 gap 不会使它变成永久重启触发器。`failed_workers` 报告 worker 能力丧失；`recording_failed`、`dropped_items_total` 和 `write_errors_total` 则分别保留数据质量的历史。

即使 enqueue 出错，seal timer 也会重新安排。数据队列容量会额外为最多 `max_active_partitions` 个 seal slot 留出空间，避免 seal 被已满的数据队列饿死。Gap marker 不占用数据准入槽位。在两次队列交换之间，其数量上限为已准入 payload slot 数加 `max_active_partitions + 1`；同一范围的另一个 marker 需要有一个中间的已准入 payload。没有中间 payload 的重复失败会合并。可选的 oldest-eviction policy 还会移除幸存 payload 周围冗余的切分点，避免逐出突发造成 control 无限累积。失败的 append 会隔离不确定的 `.parquet.failed` 文件；唯一的 `create_new` part 文件可防止后续批次截断它们。即使某个 partition 失败，所有 partition 仍会尝试 flush、seal 和 fsync。失败的 instrument definition 会从 Native 保留的缓存重试。L2 准入/写入 gap 会触发完整的 Native 托管订单簿 checkpoint，在 seal 该 partition 后以带标记初始化前缀的形式原子入队；checkpoint 已包含触发它的源更新。下一次实验从此基线开始，绝不会延续先前策略状态。独立的 Depth snapshot 和 trades 无需 L2 重建。
在检查前，将 `.failed` 文件排除于普通回测之外。恢复后的 L2 checkpoint 只恢复后续订单簿状态，不会恢复缺失的中间事件。
