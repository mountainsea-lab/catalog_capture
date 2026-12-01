# 录制 Lighter 二元期权

`nautilus-lighter-ext` 是 NautilusTrader Lighter 适配器的一个独立的非官方扩展。它直接依赖 `nautilus-lighter` 并将其重新导出为 `upstream`；它不会复制上游适配器。

当前集成录制公开主网的 Up/Down 市场。它提供固定市场录制以及 BTC/ETH 15 分钟市场的自动发现。它没有执行客户端、已认证的账户请求或 K 线输出。

## 构建与运行

请先按照[依赖设置](../getting_started/installation.md)操作。Nautilus 修订版固定在仓库的 CI 工作流中。

```sh
./scripts/cargo.sh build -p catalog-capture-cli --no-default-features --features venue-lighter-ext
./target/debug/catalog-capture-cli run --config examples/capture.lighter-updown-15m.toml
```

[自动录制配置](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.lighter-updown-15m.toml)无需工具 ID 即可录制 BTC 和 ETH。它会一直运行直到收到 Ctrl+C 或 SIGTERM，并使用分段模式。只通过 `tag` 选择序列：

```toml
[[capture.lighter_updown]]
tag = "btc-updown-15m"

[[capture.lighter_updown]]
tag = "eth-updown-15m"
```

每个条目都会自动录制下面全部五种数据类别。不需要 `capture.instruments`、`capture.trades`、`capture.book_deltas`、`capture.index_prices` 或 OI 的 `capture.custom_data` 条目。删除其中一个选择器即可只录制 BTC 或 ETH。

发现默认使用 `refresh_secs = 10` 和 `prefetch_secs = 30`。只有在需要更改该节奏时，才在选择器内设置这些字段。录制器从交易场所响应中推导市场 ID 和到期时间，订阅后继市场，封存旧分区并释放已到期的运行时状态。目前仅支持 15m 序列；不支持将 tag 改为 `btc-updown-5m`。

使用 `kind = "lighter_binary"`、`id = "LIGHTER"`、`environment = "mainnet"`。原有的 `lighter` 客户端和 `lighter_binary` 不能共用一个节点，因为它们共享交易场所路由。其他动态期权/HIP-4 标的范围目前不能与滚动选择器组合使用。最多接受两个不同的序列和八个当前/预取市场；超出的订阅会明确失败。

## 录制的数据

| 类别 | 表示形式 | 来源与含义 |
| --- | --- | --- |
| 工具 | `BinaryOption`，ID 为 `<market_id>-BINARY.LIGHTER` | 每个市场一个以 Up 计价的合约；完整的交易场所代码位于 `raw_symbol` |
| 成交 | `TradeTick` | 公开 `trade` 频道；基于稳定 ID 去重；不包含结算支付 |
| 订单簿 | 完整 L2 `OrderBookDeltas` | `order_book` 快照和带序号的更新；没有有限深度选择器 |
| 未平仓量 | `LighterOpenInterest` CustomData | `bo_market_stats.open_interest`，精确的 Decimal 源值，包括零 |
| 预言机 | `IndexPriceUpdate` | 来自 1s `up_down_candle` 收盘价的标的 USD 预言机价格，固定为 16 位小数 |

OI 没有对应的原生 Nautilus 数值数据类别。其规范 `DataType` 为 `LighterOpenInterest`，以十进制市场 ID 作为标识符，且没有元数据。缺失的 OI 不会被转换为零。

预言机精度与二元合约的交易精度无关。转换使用 Decimal 四舍六入五成双（就近舍入，平局取偶），不使用 `f64`。工具的 `info.oracle` 记录代码、时长、提供方、数据源、单位、分辨率和精度。预言机价格是标的资产的 USD 参考价；合约订单簿/成交是以 USDC 计的每份价格。

`info.start_price` 是 `event.start_at` 时刻的精确预言机收盘价，舍入到 16 位小数。它是一个十进制字符串。当该观测值缺失或其时间戳或来源错误时，固定模式会失败。滚动模式首先发布一个不含 `start_price` 的临时工具，然后在精确的边界观测值可用时写入新的定义。读取方应选择 `ts_init` 最新的定义。在来源提供边界值之后，发布可能还需要等待一次发现刷新。

`activation_ns` 是交易场所的交易开始时间；`info.observation_start_ms` 是单独的观测开始时间。Up/Down 结果共享单一的以 Up 计价的公开订单簿；适配器不会凭空构造单独的 YES/NO 代币数据流。

## 轮转与文件边界

发现使用标准的 `RequestInstruments`/`InstrumentsResponse`。交易场所 HTTP 在数据客户端的 TaskGroup 中运行，带有取消机制和总体超时；录制负责录制选择和到期定时器。成交/订单簿的线路模型、解析器和速率限制复用自上游。传输使用 Nautilus WebSocket 的 epoch、SocketControl 和心跳处理。nonce 缺口、队列溢出或无效数据流需要重连并获取新的订单簿快照。

每个市场都有独立的成交、订单簿、OI 和预言机分区。预加载会在后继市场的观测窗口开始之前打开其文件；不存在每隔恰好 15 分钟创建一个的单一合并文件。在 `expiration_ns` 时，录制会：

1. 移除其订阅并停止接受旧市场的数据。
2. 排空并封存该市场的分区，而不关闭后继市场的文件。
3. 在 Native 处理完排队的取消订阅命令后检查其他所有者。
4. 清除未使用的工具/缓存状态；适配器释放已到期的上下文、nonce、成交去重和预言机去重状态。

静态录制所有者和其他订阅者会得到尊重。退役不会等待结算、OI 归零或订单簿为空。历史 parquet 文件会保留。迟到的 HTTP 响应不能恢复已到期的市场或重新打开已退役的文件。当后继市场拥有共享的预言机频道时，该频道保持订阅。

数据源中的某个点可能在工具到期之后才到达。此时它属于剩余的预言机订阅者，包括已预加载的后继市场。一秒的分辨率并不保证每秒都有一个点：缺失的源数据秒不会被填补或合成。因此，完整的标的预言机时间线可能跨越相邻的市场分区。

工具定义会在市场数据订阅之前刷新。一个预取市场通常有两个定义文件：临时元数据和起始价格更新。订单簿分段包含一个快照，可以使用现有的 Nautilus 目录回放路径进行校验。优雅关闭会封存 `.parquet.part` 文件。

## 测试与校验

离线测试不需要密钥或网络访问：

```sh
./scripts/cargo.sh test -p nautilus-lighter-ext --locked
./scripts/cargo.sh test -p catalog-capture-runtime-adapter --lib --locked
```

测试夹具覆盖五种数据类别的目录往返、Decimal 精度、缺失/为零的 OI、重复成交、结算过滤、共享预言机所有者、nonce 缺口、重连/epoch 隔离、重置、精确的起始边界、分页限制，以及在 OI 非零情况下的到期清理。加速轮转测试使用真实的 LiveNode、录制 actor 和 parquet 目录，包括跨越到期的过时 HTTP 响应，以及在旧文件封存期间继续写入的后继市场。

一个需手动启用的主网冒烟测试会选择一个当前的 ETH 市场，录制 20 秒，然后读取目录并回放订单簿。成功时会删除其临时目录。将 `LIGHTER_TEST_CATALOG` 设置为一个新目录即可保留它：

```sh
./scripts/cargo.sh test -p nautilus-lighter-ext --test live_capture mainnet_fixed_market_catalog_readback -- --ignored --nocapture
```

若要在同一进程中跨越两个边界运行，请使用滚动 CLI 配置，在第二次轮转后优雅停止，并读回 BTC/ETH 的三代数据：

```sh
LIGHTER_TEST_CATALOG=/absolute/path/to/catalog \
LIGHTER_TEST_GENERATIONS=3 \
./scripts/cargo.sh test -p nautilus-lighter-ext --test live_capture rolling_catalog_readback -- --ignored --nocapture
```

读回测试检查每种数据类别是否存在、起始价格、规范的 OI 标识、成交去重、16 位小数的预言机值、已退役缓存的审计、订单簿回放，以及是否不存在未完成的文件。报告输出到 stdout。

读回会在优雅关闭后校验每个选定的市场和数据类别。短时冒烟测试或跨越两个边界的运行并不能证明多小时稳定性或强制断线后的恢复能力。请将原始运维录制数据放在版本化文档之外。

## 固定市场诊断

显式的工具选择器仍受支持，用于有针对性的诊断。[静态选择器测试夹具](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-cli/test_data/lighter_binary_fixed.toml)包含的历史 ID 仅用于配置回归测试；它不是运维人员使用的录制配置。诊断运行需要将每个 ID 替换为 `/api/v1/events` 中当前处于观测期、且其精确起始价格观测值可用的市场。固定市场模式不会自动替换 ID。请使用上面的自动配置进行持续录制。

## 协议参考

- [官方二元市场数据文档](https://apidocs.lighter.xyz/docs/binary-options-websocket)
- [官方持仓与结算文档](https://apidocs.lighter.xyz/docs/binary-options-positions-and-settlement)
- [官方 Python SDK EventApi](https://github.com/elliottech/lighter-python/blob/56b3537cd311117a5a665d74db4c2cce7da155de/docs/EventApi.md)
- [官方 Python SDK UpdownApi](https://github.com/elliottech/lighter-python/blob/56b3537cd311117a5a665d74db4c2cce7da155de/docs/UpdownApi.md)

SDK 是协议参考，而不是运行时依赖。随着上游增加二元期权支持，可以在保留 Nautilus 数据类型、标识符和录制契约的同时，逐个替换扩展中的端点/解析器。
