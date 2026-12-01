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
