# 自定义数据

当适配器已经用内置数据族对数据建模时，应优先使用内置数据族（quotes、trades、bars、book deltas、greeks 等）。

仅当适配器发出对研究至关重要、但不属于内置数据族的类型时，才使用**自定义数据**（例如 DVOL、book summary、open interest）。

## 配置通道（严格）

| 通道 | TOML | 磁盘位置 |
|---------|------|---------|
| 流 / 订阅 | `[[capture.custom_data]]` | `data/custom/{TypeName}/` |
| 轮询 / 请求 | `[[capture.custom_data_requests]]` | 相同 sink 路径 |

通道错误 → 验证失败。订阅和请求共享相同的目录前缀，因此 loader 无需关心该类型是如何获取的。

## 规则

- 优先使用适配器已经发出的类型；默认不要自行创造研究 schema。
- 启用指标时，请求任务会在 `/metrics` 上公开计数器。
- 示例见：`capture.deribit-dvol.toml`、`capture.deribit-btc-book-summary.toml`、`capture.hyperliquid-open-interest.toml`。

## Binance 当前未平仓量

`BinanceFuturesOpenInterest` 仅支持请求方式。Recorder 会复用固定版本的 Native Binance DataClient、Decimal 模型、Arrow 注册和 catalog decoder；不会发起第二个 HTTP 请求，也不会引入另一套 OI schema。

参见 `examples/capture.binance-futures-open-interest.toml`，其中按品种每 5 秒轮询一次 BTC/ETH。这是显式的 recorder 设置，并非 Binance 刷新保证；通用请求默认值保持不变。将 `metadata.instrument_id` 设置为规范的 Binance Futures instrument。Resolver 会提供相同的 catalog identifier、记录其 instrument definition，并选择匹配的已配置 Futures client。显式 `client_id` 必须匹配该产品 client；缺少匹配或匹配存在歧义时会被拒绝。

行存储在 `data/custom/BinanceFuturesOpenInterest/{instrument_id}/` 下。Native `ts_event` 标识交易所快照时间，`ts_init` 在 REST 响应后赋值。Recorder 会保留两者以及精确的 Decimal OI 数量，不会将其转换为 USD notional。Segment 文件在 seal 或有序关闭后可供查询。

轮询响应接受 Native 单个 `CustomData` 和批量 `Vec<CustomData>` payload。Native request ID 用于关联完成状态；迟到响应保留其自身的 Native 时间戳，且不能完成后继轮询。未知 payload 属于记录错误，而不是成功的零行响应。此配置不启用历史 OI。

离线 `current_oi` 测试会针对本地合成交易所响应执行真实的 Native Binance HTTP 请求，随后测试 actor 响应生命周期、segment sealing 和 Native catalog readback。测试会验证两个品种、精确数量和时间戳以及迟到响应隔离；它们不能证明 mainnet 可用性。
