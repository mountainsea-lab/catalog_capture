# 架构

## 数据流

```text
TOML → catalog-capture-cli → LiveNode + CatalogCaptureActor
                                  ↑                 ↓
                         venue data adapters   catalog-capture-core
                                                    ↓
                                       ParquetDataCatalog + run metadata
```

CLI 组合成一个产品二进制文件。其可选的 `predict-node` 命令将 Rust 策略与采集 actor 分开托管。两者都使用锁定版本的 Nautilus fork；请参阅[安装](../getting_started/installation.md)和 [Predict 执行契约](../predict-execution-adapter-design.md)。

## 所有权

| 组件 | 拥有 | 不拥有 |
| --- | --- | --- |
| 场所适配器（`nautilus-predict`、`nautilus-extended`、`nautilus-lighter-ext`、上游适配器） | 场所传输、线路模型、工具转换以及交易所命令/事件 | 采集文件、策略决策或第二套 Native 订单账本 |
| `catalog-capture-core` | 采集计划、纯粹的市场范围选择规则、缓冲、分区、刷新和目录元数据 | 场所传输或适配器模型别名 |
| `catalog-capture-runtime-adapter` | Nautilus 数据 actor、订阅、轮询和动态市场范围变更 | Parquet 编码或交易所协议 |
| `catalog-capture-cli` | 配置、凭据、节点组装和操作员命令 | 重复的采集状态或场所状态 |
| Nautilus Engine、Cache、Portfolio 和 RiskEngine | 订单生命周期、持仓、账户状态和风险决策 | 场所特定的签名和传输 |

运行时 actor 消费 Nautilus 事件，并将采集项传给核心 sink。策略通过 Native 接收执行事件；采集 actor 不在其订单路径中。订阅与请求自定义数据仍保持分离，因为它们是不同的 Native 命令。

核心计划目前会识别 `PredictCryptoUpDown` 自定义数据名称，以便为没有静态工具 ID 的滚动市场预留工具定义预算。这是计划特有的例外；它并不能成为将 Predict 传输或模型别名导入采集核心的理由。

## 匹配体育赛事发现

CLI 异步查询配对目录，并将限定于 generation 的结果发布给现有采集 actor。actor 协调动态订阅，并写入与静态选择器相同的 Native 数据族。发现和排名不在市场数据回调中运行。有关当前保证和缺口，请参阅[选择与交接](matched-sports-discovery.md)。

## 简化规则

在添加另一层之前，先移除透传 API 和重复状态。将线路事实保留在场所适配器中，将采集策略保留在 actor/core 边界上，并将订单/持仓权威状态保留在 Native 中。采集热路径执行过滤、分区和批处理；异步发现和交易所查询位于其外部。
