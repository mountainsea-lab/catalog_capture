# 分析录制器内存

当录制过程中 RSS 持续上升，或市场轮转似乎保留了状态时，请使用此流程。先从标准构建开始，然后使用临时的分析构建将存活的内存分配归因到调用栈。堆分析工作流遵循 [Paradigm Reth 的性能分析指南](https://reth.rs/run/faq/profiling/)，并使用 jemalloc 的 `jeprof`。

## 建立基线

记录录制器和 Nautilus 的修订版、主机、启用的交易场所、数据源模式、持续时间和封存计划。使用有界的运行和单独的目录。保持压力限制启用，并在多次市场轮转之前和之后，以及在连续封存间隔的相同阶段进行采样。

- 对于本地混合录制，将 [`capture.predict-binance-bitfinex-btc.toml`](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.predict-binance-bitfinex-btc.toml) 复制到一个临时目录。保留 Predict BTC 5m/15m 和 Bitfinex BTC/USDT L3。将 Binance 交易场所改为 `kind = "binance_futures"` 并设置 `product_type = "usd_m"`，将工具 ID 改为 `BTCUSDT-PERP.BINANCE`，并设置 Binance L2 `depth = 50`。按照[凭据指南](credentials.md)提供 Predict 凭据。
- 对于 Binance Spot SBE 事故，请使用原始的 SBE 订阅和目标 Linux 主机。在相同设置下，比较仅 Binance 与混合录制。本地期货数据源以不同于 Spot SBE 的负载来测试轮转和写入。
- 对于仅 Bitfinex，请使用 [L3 示例](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.bitfinex-spot-l3.toml)。较短的封存间隔可以测试与按小时切分相同的文件交接。

将操作系统 RSS 与 `native_data_queue_depth`、`native_data_dispatched` 和 `native_data_busy_ns` 的变化量，以及写入器队列、进行中和已缓冲字节计数器进行比较。在 macOS 上使用 `ps -o rss= -p "$pid"` 获取以 KiB 为单位的当前 RSS，因为录制器在 macOS 上的 RSS 指标报告的是峰值。在 macOS 上，`vmmap -summary "$pid"` 还可以显示分配器和内存映射类别。

## 采集堆分析数据

使用一个具有相同 Nautilus 修订版的一次性检出。在 CLI crate 的 `[dependencies]` 中添加分析实验所用的分配器。

```toml
tikv-jemallocator = { version = "=0.7.0", features = ["profiling", "stats"] }
tikv-jemalloc-ctl = { version = "=0.7.0", features = ["stats"] }
```

在 `crates/catalog-capture-cli/src/main.rs` 中注册它。

```rust
#[global_allocator]
static PROFILING_ALLOCATOR: tikv_jemallocator::Jemalloc = tikv_jemallocator::Jemalloc;
```

构建带符号的优化二进制，并使用一个设置了有限 `runtime.capture_seconds` 和隔离的 `output.catalog_uri` 的临时 TOML 运行它。当临时检出中没有本地 `env/` 目录时，请将现有凭据文件的绝对路径导出为 `PREDICT_CREDENTIALS_FILE`。

```bash
run_dir=$(mktemp -d "${TMPDIR:-/tmp}/catalog-capture-profile.XXXXXX")
# Save the bounded config as "$run_dir/capture.toml" with catalog_uri = "file://<run_dir>/catalog".
mkdir "$run_dir/heap"
CARGO_PROFILE_RELEASE_DEBUG=1 CARGO_PROFILE_RELEASE_STRIP=none \
  ./scripts/cargo.sh build --release -p catalog-capture-cli \
  --no-default-features --features venue-predict,venue-binance,venue-bitfinex

binary="$PWD/target/release/catalog-capture-cli"
_RJEM_MALLOC_CONF="prof:true,prof_active:true,lg_prof_sample:16,lg_prof_interval:27,prof_prefix:$run_dir/heap/capture" \
  "$binary" run --config "$run_dir/capture.toml" > "$run_dir/capture.log" 2>&1 &
pid=$!
```

间隔转储由已分配的字节数驱动。为了获得与精确状态转换相关联的样本，诊断运行在一个临时的 `SIGUSR1` 处理器中以及 `node.run().await` 返回之后使用了 `prof.dump`。在分析检出中，通过 `tokio::task::spawn_blocking` 调度由信号触发的转储。在读取 `stats::allocated`、`stats::active` 和 `stats::resident` 之前推进 `tikv_jemalloc_ctl::epoch`。参见 [jemalloc 手册](https://jemalloc.net/jemalloc.3.html)。

将确切的可执行文件及其符号与分析数据放在一起。使用对应 jemalloc 版本的 `jeprof` 比较同一构建的两个转储。选择一个预热之后的转储，以及另一个轮转之后或积压排空之后的转储。

```bash
jeprof --text --show_bytes --inuse_space --base="$early_heap" "$binary" "$late_heap"
```

在运行和分析期间保持可执行文件路径不变，以便转储中的映射路径能够解析。如果报告只显示地址，请先解决符号化问题，再根据单个调用栈得出结论。

## 解读结果

| 观察 | 检查内容 |
| --- | --- |
| Native 队列增长而写入器队列保持较低 | 比较到达速率和调度速率，并检查消费者的热点调用栈。在一次性构建中让消费者暂停一次，可以确认排队事件在堆差异中的表现。 |
| 写入器入口队列已清空，但进行中字节数或存在时间仍然很高 | 检查编码、同步和封存的耗时。入口队列为空时，工作线程仍可能处于阻塞状态。 |
| 队列已排空，但每次轮转后存活分配仍上升 | 比较已退役和活动的工具、订单簿、订阅和写入器数量。使用堆差异找出被保留的对象。 |
| 封存后存活分配下降而 RSS 仍保持较高 | 检查分配器的常驻页和其他内存映射。比较多个边界以确定趋势。 |

在本地非 SBE 检查中，注入的八秒消费者暂停暴露了排队事件的分配调用栈，并且在调度恢复后队列被排空。在另一次标准运行中，当前的 malloc 分配在一次按小时封存期间下降，而 RSS 上升。这些检查将临时积压和被保留的内存页与不断上升的存活堆基线区分开来。Linux Spot SBE 需要单独进行长时间浸泡测试。

完成有界运行并校验已封存的文件。对于混合示例，还需检查 Predict 已退役的窗口是否有各自独立的文件。

```bash
wait "$pid"
"$binary" validate-order-book --catalog-uri "file://$run_dir/catalog" \
  --instrument-id BTCUSDT-PERP.BINANCE --instrument-id BTCUST.BITFINEX
```

将录制结果以及任何缺口、丢弃或写入错误与堆分析结果一起记录。在关闭和回放之后，删除临时录制数据和分析检出。不要将目录、凭据、堆转储和原始日志纳入版本控制。
