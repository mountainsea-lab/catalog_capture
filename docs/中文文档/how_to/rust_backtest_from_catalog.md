# 在 Rust 中重放已录制的目录

录制会直接写入标准 Native Parquet，无需暂存或格式转换。对于早于 v0.65 持久化重构的目录，在使用当前读取器前，请将其迁移到独立的空目标目录中。

Bullet 录制会在每个来源缺口边界之前，将显式的 Native 订单簿失效
CLEAR 控制持久化到 Parquet。普通 Native catalog 查询因此可以向同一个
BacktestEngine 提供已录制的重置、替换快照和后续增量，无需连续性加载器或合成重置。
这样既保留引擎／策略状态，又能正确重置订单簿的序列高水位；来源缺口仍然存在，
并保留在质量元数据中。[Bullet 验收测试](bullet-capture.md#read-through-one-native-backtestengine)
会直接测试扁平 Native Delta 输入。下方窗口 API 仍可用于有意相互独立的实验，
并不表示引擎存在限制。

## 读取独立的重放窗口

对以工具为键的市场数据使用录制窗口读取器。普通 Native 目录查询会忽略连续性元数据和本地初始化前缀。它们适合检查，但直接拼接原始数据可能跨越已知缺口。

```rust,ignore
use catalog_capture_core::{read_book_replay_windows, read_replay_windows};
use nautilus_model::{data::{OrderBookDepth, TradeTick}, identifiers::InstrumentId};
use std::path::Path;

let root = Path::new("data/predict-crypto-updown");
let id = InstrumentId::from("BTCUSDT.BINANCE");
let books = read_book_replay_windows(root, id)?;
let trades = read_replay_windows::<TradeTick>(root, id)?;
// For Predict, use its recorded YES instrument ID:
// let depths = read_replay_windows::<OrderBookDepth>(root, predict_id)?;

for window in books {
    anyhow::ensure!(window.has_book_baseline(), "missing L2 initialization");
    // Create a fresh Native BacktestEngine, strategy, account and book.
    // Initialize and warm up all required feeds within this continuous window.
    // Pass window.data as Native Data::BookDeltas, with aligned trades/depth.
    // Run, collect results and dispose before starting another window.
}
```

`x..A + gap + C..y` 是两个独立实验。不要跨缺口保留头寸、指标或未完成订单。`common_replay_ranges` 会取所需数据流已观测范围的交集；它不能证明交易场所可用性，也不会自动提供初始化/预热。

一个健康窗口内按小时进行的物理封存仍保持连续。中间的托管订单簿初始化前缀会被跳过。在保留策略删除原始基线后，如果保留前缀的来源锚点有效，它可以初始化一个新实验。扁平 L2 行在进入 Native 撮合引擎前按 `F_LAST` 分组。来源时间戳和字段不会被改写。

当前读取操作会在内存中实例化某个工具的所有窗口。没有连续性元数据的旧版文件仍可由 Native 读取，但会被此窗口读取器拒绝。在选择数据前，请检查质量历史和交易场所覆盖情况。

## Bitfinex 现货 L3

使用 `--no-default-features --features venue-bitfinex` 构建录制器并运行 `examples/capture.bitfinex-spot-l3.toml`。该示例录制 BTC/USD 和 ETH/USD 的 R0 深度 250。相同选择器可用于任何已上市的主网现货交易对符号，例如 `ETHBTC.BITFINEX`、`BTCUST.BITFINEX` 或 `AVAX:USD.BITFINEX`。适配器在连接时检查官方现货目录，并在工具 ID 中保留交易场所符号。定义中的货币别名遵循交易场所元数据，因此 `BTCUST` 的报价货币为 `USDT`。一个录制器连接最多支持 25 个已配置的 R0 订单簿。

该配置录制工具定义和订单簿增量。每个市场使用标准的 `order_book_deltas/<instrument_id>` 目录布局，并保留其原始订单 ID、帧序列和交易场所时间戳。

订单簿重放读取器和 `validate-order-book` 都对该交易场所使用 `L3_MBO`。请使用 `BookType::L3_MBO` 配置回测交易场所。验证会分别报告活动订单数和价格层级数。来源缺口会终止当前窗口，新的 R0 快照则启动下一个窗口。

适配器会在下一个匹配的 Bitfinex 校验和之后发布批次。`ts_init` 是校验和使这些帧对 Nautilus 可用时的本地时间。每个工具都保留其原始帧顺序。校验和覆盖每侧最优的 25 个订单。关闭时，已录制窗口结束于最新的已验证帧。R0 表示可见深度，移除操作不携带成交或取消原因。

## 使用较早接收的差异进行恢复

固定版本的 Binance 适配器会将较早缓冲差异的 `ts_init` 提升到已接受的 REST 快照时间。旧录制可能包含时间戳早于该快照的差异。分段录制会保留 Native 发布顺序。`read_replay_windows::<OrderBookDelta>` 是原始读取器；它不承诺按时间戳排序可构成有效重放。

对于在已知恢复和所需预热之后开始的研究区间，请使用：

```rust,ignore
let windows = catalog_capture_core::read_book_replay_windows_in_range(
    root, id, research_start, research_end,
)?;
```

此前的发布前缀会应用于 Native `OrderBook`；在请求的起点发出一个派生的初始化快照，随后是未经修改的来源帧。如果前缀包含比请求起点更新的时间戳，或剩余后缀仍非单调，则会被拒绝。保留的检查点录制时间也会得到遵守。加载器不会推断恢复完成、还原指标历史，也不会确定跨数据流可用性。请单独对齐成交/深度和策略预热。普通健康窗口读取保持不变。

旧版 `validate-order-book` 命令通过 Native 按时间戳排序的目录查询进行读取。其成帧/最终订单簿检查不会验证此原始恢复顺序，也不能证明回测具备窗口感知能力。此契约请使用原始/窗口 API 和下方集成检查。生产恢复录制使用 segment 模式；chunked 冒烟写入保留 Native 目录的时间戳前置条件。

## 验证

```bash
./scripts/cargo.sh test -p catalog-capture-core --lib replay::tests
./scripts/cargo.sh test -p catalog-capture-runtime-adapter --test replay_windows
```

集成测试针对 L2/成交和完整深度/成交，对同一 Rust 策略通过 LiveNode 和 BacktestEngine 的回调与决策进行比较，其中包括普通封存。缺口窗口会启动独立引擎。这些是注入数据测试，不能证明真实执行成交，也不能证明独立数据流之间的全局顺序。

请参阅[重放策略](../developer_guide/realtime-adapters.md#faithful-replay-across-file-boundaries)和[分段生命周期](../concepts/segment_lifecycle.md#order-book-initialization-and-replay-windows)。

一项可选检查可以读取已完成的公开 BTC/ETH/BNB Futures depth=50 录制（`@depth@0ms`），起点由操作员选择，且位于恢复和预热之后：

```bash
FUTURES_RECOVERY_CATALOG=/absolute/path/to/catalog \
FUTURES_RECOVERY_START_NS=<start-nanoseconds> \
  ./scripts/cargo.sh test --workspace --test replay_windows \
  recorded_futures_recovery_matches_native_backtest_after_explicit_start -- --ignored
```

此旧录制检查要求观测到恢复时间下降，运行实际的 Native BacktestEngine，并将其已交付帧的最终订单簿与按发布顺序进行的原始重建比较。它不会发送订单。它不是实时策略日志，也不是多数据流延迟/可用性基准。
