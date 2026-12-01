# Lighter XEMM 录制

使用 [`capture.lighter-xemm-openai-anthropic.toml`](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.lighter-xemm-openai-anthropic.toml) 从 Lighter 和 Robinhood Chain 两个部署录制相同的永续合约代码，用于跨交易场所做市。

## 交易场所分离

两个部署都使用上游 `nautilus-lighter` 适配器。每个部署保留一个 `[[venues]]` 条目：

```toml
[[venues]]
id = "lighter_main"
kind = "lighter"
deployment = "lighter"
environment = "mainnet"

[[venues]]
id = "lighter_robinhood_main"
kind = "lighter"
deployment = "robinhood"
environment = "mainnet"
```

适配器会分配不同的 Nautilus 交易场所，因此也会分配不同的 ID，例如 `OPENAI-PERP.LIGHTER` 和 `OPENAI-PERP.LIGHTER_ROBINHOOD`。

## 推荐数据

XEMM 基线只录制原生 Nautilus 数据：

| 数据 | 录制类别 | 用途 |
|------|----------------|---------|
| L2 快照和增量 | `book_deltas` | 重建可成交深度和价差 |
| 成交 tick | `trades` | 观察成交和主动方流向 |
| 标记价格 | `mark_prices` | 比较交易场所标记价格与执行参考价 |
| 指数价格 | `index_prices` | 比较预言机/指数基差 |
| 资金费率 | `funding_rates` | 估算持仓成本和跨交易场所资金费率优势 |
| 工具定义 | `instruments` | 保留精度、合约和交易场所元数据 |

这些数据流不需要 CustomData。Lighter 适配器会先发送初始订单簿快照，随后发送增量，而 Nautilus 的录制 actor 也会维护每小时的订单簿检查点。

上游 Lighter 市场统计载荷还包含未平仓量和每日成交量，但目前它没有作为标准 Nautilus `Data` 变体暴露。只有当 XEMM 信号明确需要这些字段时，才添加专用的自定义类型；不要在项目本地的 schema 中重复资金费率、标记价格、指数价格、成交或订单簿。

## 验证

```bash
make build-release-capture
./bin/catalog-capture-cli validate \
  --config examples/capture.lighter-xemm-openai-anthropic.toml
./bin/catalog-capture-cli run \
  --config examples/capture.lighter-xemm-openai-anthropic.toml
```

在短时间实时运行后，使用 Nautilus `ParquetDataCatalog` 读取目录，分别查询每个完全限定的工具 ID。两个交易场所绝不能合并到同一个工具 ID 下。
