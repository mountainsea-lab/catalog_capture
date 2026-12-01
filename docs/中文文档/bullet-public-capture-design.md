# Bullet 公共数据捕获契约

只读 `nautilus-bullet` 适配器使用 Native HTTP/WebSocket 传输、`DataClient`、`TaskGroup`、模型和 Parquet 编解码器。通过 `venue-bullet` 或 `all-venues` 启用。官方 SDK 提供协议定义，而不是第二套传输或连接管理器。

## 支持的数据

| 数据族 | 来源与映射 |
| --- | --- |
| 标的 | `/fapi/v1/exchangeInfo`；`CryptoPerpetual`、原生原始符号及货币 |
| L2 | 显式 `depth=20`、`L2_MBP`、`SYMBOL@depth20`；源快照及绝对数量增量 |
| 成交 | `SYMBOL@aggTrade`；Native `TradeTick`、聚合 ID `a`、价格 `p`、数量 `q` |
| 标记/指数 | 共享 `SYMBOL@markPrice`；独立拥有的 Native 价格订阅 |
| 已结算资金费率 | `/fapi/v1/fundingRate`；Native 每小时总额 `FundingRateUpdate` |
| 资金费率估算 | 请求式 `BulletFundingEstimate`，通过 Native 录制器作业采样 |

执行、私有数据流、全深度订单簿、BBO、强制平仓和未平仓量不在此适配器的支持范围内。SDK 暴露 `aggTrade`，但没有单独的公共原始成交主题；适配器不会在本地聚合成交。[捕获指南](how_to/bullet-capture.md)包含配置和检查方法。

## 协议权威来源

- [Bullet Rust SDK 0.0.48，固定版本源码](https://github.com/bulletxyz/bullet-rust-sdk/tree/79e25490d6de2acf9a25d02a791f1f7745950ef5)：`rust/src/ws/topics.rs`、`models.rs` 和 `rust/openapi.json`。
- [补充线路接口](https://github.com/bulletxyz/bullet-ws-interface/blob/6c8c6339344adccb5f327ae9df5f0856b37538db/src/server.rs)：经过独立审查的线路类型和上游成交夹具；不声称其为 SDK 依赖解析出的修订版本。
- 官方 [WS 参考](https://tradingapi.bullet.xyz/docs/ws/)、[REST 参考](https://tradingapi.bullet.xyz/docs/rest)和[连接参考](https://tradingapi.bullet.xyz/docs/connectivity.html)。
- [版本化夹具来源记录](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-bullet/test_data/README.md)。

实时资金费率 API 包含固定 SDK 模式中缺失的必需乘数/价差字段。缺少字段时解析失败，而不会填入默认值。

## 身份、精度与时间

`BTC-USD` 映射为 `BTC-USD-PERP.BULLET`。每次连接 `DataClient` 时加载定义，并在该任务代内保持不可变。精确 ID 提供程序会拒绝缺失、外部或不受支持的 ID。支持的 `CryptoPerp` 状态为 `TRADING`、`POST_ONLY`、`CANCEL_ONLY` 和 `HALT`；不提供动态上架刷新。

增量来自 `PRICE_FILTER.tickSize` 和 `LOT_SIZE.stepSize`。价格精度取声明的价格精度与规范化 tick 精度中的较大值；数量精度来自规范化的 lot step。尽管 `quantityPrecision=0`，BTC 夹具的价格精度为 8、tick 为 1、lot step 为 0.0001。基础货币、报价货币和保证金币种保留其 API 身份。保留正数过滤限制；零表示禁用限制。无效或相互矛盾的过滤器会导致失败。

价格和数量在完成受检转换之前保持为十进制字符串；数值 ID 在构造 Native 身份之前保持为整数。超出标的精度的订单簿/成交值会导致失败。标记/指数值在标的价格精度下使用 Native 四舍六入五成双。标准价格目录包含这些规范化舍入值；可选的标记执行身份保留在线路模型上。

| 观察项 | Native `ts_event` |
| --- | --- |
| 订单簿 | 链状态 `T`，单位为微秒，乘以 1,000 |
| 成交 | 成交 `T`，单位为微秒，乘以 1,000 |
| 标记/指数 | 发布时间 `E`，单位为微秒，乘以 1,000 |
| 已结算资金费率 | 历史 `fundingTime`，单位为微秒，乘以 1,000 |
| 资金费率估算 | 溢价指数 `time`，单位为毫秒，乘以 1,000,000 |

`ts_init` 单独记录本地接收/准入时间。转换使用受检整数运算。源时钟可能领先于主机时钟；不会钳制时间戳。

## L2 序列与恢复

Native `OrderBookDelta.sequence` 保留源 `u`。适配器验证 `U == u`；增量消息要求已有当前快照、`pu == previous_u` 且 `u > pu`。数量为零时移除价位；其他数量均为绝对值。所有快照行都带有 `F_SNAPSHOT`，且仅最后一行带有 `F_LAST`。空快照会清空订单簿。空增量不产生 Native 批次，但仍会推进线路游标。

数据源为深度 5/10/20/100 定义了相同的变更驱动频率，并忽略速度后缀。top-20 订阅会收到每次更新，包括仅较深层发生变化时的空消息。本地不会采样或合并。离开 top 20 的价位以零数量到达；进入的价位携带完整数量。

一个会话任务拥有预期订阅、待处理操作和发布。准入之前，ACK ID、操作和成功结果必须匹配。标记与指数拥有独立的逻辑引用，但共享一个物理订阅。最后一个引用释放时会停用该数据流。新所有者会等待尚未完成的取消订阅 ACK，然后再重新订阅。错误先于成功/数据消息解码。

会话在传输丢失、帧、健康检查和取消之外，还会轮询一个绑定 epoch 的订阅写入。旧 epoch 在解析之前就会被拒绝。Native 传输负责重连；适配器重放预期订阅并等待新快照。间隙、格式错误的受支持帧、溢出或超时会使当前 epoch 失败。早于最后发布状态的源订单簿时间会被拒绝。

传输丢失会使用 Native CLEAR 将每个就绪订单簿失效一次：`sequence=0`、`F_LAST`，**无 `F_SNAPSHOT`**。其事件时间为最后发布的订单簿状态时间；接收时间为本地检测到丢失的时间。连接内快照若具有较低的 `u`，或具有较高的 `u` 但其 `pu` 未衔接当前游标，同样会先执行这一失效操作。在相同 `u` 处重复快照不意味着存在间隙。会话拆除会使就绪订单簿失效；`DataClient` 重连会先排空旧任务代，再进行替换。

| 资源 | 上限 |
| --- | --- |
| 原始入口 / ACK 前暂存 | 各 256 项和 8 MiB，并设全局暂存限制 |
| WS 消息 | 2 MiB |
| 命令队列 | 256 条命令 |
| 订阅 ACK / 首个快照 | 10 秒 |
| 心跳 | 每 20 秒发送应用层 PING；Native 对端超时 65 秒 |
| 重连延迟 | 1–30 秒，带抖动的指数退避 |

成交去重会在传输重连期间为每个标的保留 10,000 个聚合 ID，并在成功发布后提交 ID。`m=true` 表示卖方主动成交；`false` 表示买方主动成交。最后一个成交订阅取消时会停用去重状态。已弃用的账户/费用占位符会被忽略。不会回填任意早期的重放数据和错过的成交。

## Parquet 与 Native 回测

录制器在封存旧连续性窗口**之前**，将适配器的失效 CLEAR 写入普通 Native `OrderBookDelta` Parquet。它会保留该控制项的时间戳和标志，并单独记录源数据间隙。

数据流依次为源 A、持久化的无标志 CLEAR、源 B 快照，然后是 B 增量。普通 Native 目录查询可为一个未经修改的 `BacktestEngine` 提供数据，无需连续性加载器或重放时重置注入。只有本地控制项使用序列零；源 `u` 保持不变。验证源一致性时，该控制项不同于交易所快照。

连续的周期快照保留在同一窗口中。健康的每小时轮转会写入一个托管订单簿初始化项，其中包含最后应用的 `u`，但不会将其递增。无效订单簿不能生成缓存初始化项，也不能从未经检查的增量恢复。普通文件以快照开头；仅含控制项的文件可以只包含一个无标志 CLEAR。Native 回读会根据完整的前序源订单簿检查初始化项，包括价格和数量。

存在源数据间隙时，生产质量判定保持为不完整。恢复后的订单簿和成功的回测不能重现缺失的观察结果，也不能证明中断期间的成交有效。不会追溯修复没有持久化失效控制的现有目录。窗口读取器仍可用于独立实验。

## 资金费率契约

历史端点报告八小时总费率，而结算每小时进行一次。标准 Native 资金费率记录使用：

- `rate = source fundingRate / 8`，可精确表示且可逆；
- `interval = Some(60)`，`next_funding_ns = None`；
- 历史结算时间，绝不使用预测时间或本地启动时间。

标的 `info.funding_rate_contract` 将其标识为 `settled_gross`，记录基准为 60 分钟，源基准为 480 分钟，源为 `/fapi/v1/fundingRate`，且 `funding_spread_applied=false`。

仅支持 `fundingIntervalHours=1`。历史记录必须具有正确的符号、正数且按小时对齐的微秒时间戳，以及严格递增的时间。支持零费率/负费率。WS `markPriceUpdate.r`、预期的下一次资金费率时间和估算滚动不会产生虚构的已确认结算。

`BulletFundingEstimate` 保留 `estimated_rate_8h`、`reported_last_rate_8h`、`interval_minutes`、`next_funding_ns`、八小时上限/下限、已应用的乘数和资金费率价差。这六个十进制字段使用 Native serde 支持的 UTF-8 存储，以保留精确值和小数位，而不是使用通用 Arrow scale 16。乘数不会重复应用；价差是元数据，不是对标准总费率的本地调整，也不能证明账户的净付款。

规范自定义 DataType 为 `BulletFundingEstimate`，标识符等于完整的 InstrumentId，元数据仅包含 `instrument_id`。请求仅支持当前快照。每五秒采样无法捕获估算值的每次中间变化。溢价指数的下一资金费率时间以毫秒为单位，与历史记录的微秒时间分开转换。

一个由 `TaskGroup` 拥有的工作器跟踪资金费率所有者和获取代，与 WS epoch 相互独立。冷启动获取会发出一次最新历史行（`limit=1`）。后续轮询使用 `startTime=last_published_us+1&limit=1000`。只有成功发布才会推进游标；失败时保留游标以供重试。来自已停用所有者的结果会被丢弃。进程重启后从最新历史基线开始；游标不持久化。估算请求保留 Native 请求身份，并随其任务代一起取消。
