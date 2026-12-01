# 录制 Binance Prophet 市场数据

`venue-prophet` 功能用于录制公开的 Binance Pick 活动数据流。请从仓库根目录运行：

```sh
./scripts/cargo.sh build -p catalog-capture-cli --no-default-features --features venue-prophet
./target/debug/catalog-capture-cli validate --config examples/capture.prophet.toml
./target/debug/catalog-capture-cli run --config examples/capture.prophet.toml
```

该配置使用当前活动的固定市场 ID。若要录制其他市场，请替换两个选择器中的示例市场 ID。客户端会从当前赛季的事件列表中加载最多八个已配置市场。工具 ID 的格式为 `<marketId>-0.PROPHET`；`0` 指交易场所的第一个结果，其名称可以是 Yes 或队伍名称。定义中包含赛季、事件 slug、Binance 市场和主题 ID，以及两个结果代币 ID。

| 选择器 | 目录记录 |
| --- | --- |
| `capture.book_depth`，其中 `book_type = "L2_MBP"` | 完整的所提供深度快照及其 `BinaryOption` 定义 |
| `ProphetLastTradePrice`，以十进制市场 ID 作为标识符 | 带有来源时间和接收时间的最新价格观测值 |

最新价格帧可能重复，且没有成交标识或数量。它们会作为自定义数据录制。在 Nautilus 模型中，工具货币 `SCORE` 表示活动积分。此配置既不需要 API 密钥，也不需要登录。

客户端会解析每个活跃市场的两个公开 `subKeys`，等待 WebSocket 确认，并在请求深度时获取 REST 深度快照。重连会打开新连接并再次解析其订阅密钥。来源时间戳较旧的数据不能替换较新发布的订单簿。在短时间运行期间，交易清淡的市场可能只会提供 REST 深度快照。

Prophet 使用 Binance 网站的 `predictx` BAPI 和 WebSocket 协议。Binance Wallet 的签名 SAPI 使用不同的路由，并且可能针对同一结果代币报告不同的深度。请将这两个来源存储在不同的标识下。

## 来源和目录布局

| 数据 | 来源 | 目录路径 |
| --- | --- | --- |
| 工具定义 | Prophet 赛季查询和 `predictx/event/list` | `data/binary_option/<instrument_id>/` |
| 深度 | `PREDICTX_OBOOK` 和启动时的 `predictx/order-book` 快照 | `data/order_book_depths/<instrument_id>/` |
| 最新价格 | `PREDICTX_TRADE` | `data/custom/ProphetLastTradePrice/<market_id>/` |

所有路径均相对于目录根目录。若要进行有界运行，请将 `runtime.capture_seconds` 设置为正值，并检查这些目录下是否出现已封存的 Parquet 文件。交易清淡的市场在该时间段内可能不会发出最新价格帧。使用以下命令运行离线重连测试：

```sh
./scripts/cargo.sh test -p nautilus-binance-prediction --lib --locked
```
