# Extended 公共数据采集设计

`nautilus-extended` crate 通过 Nautilus 接口提供公共市场数据。本文档定义线协议语义、状态所有权和生命周期要求。旧版 Extended 工作区仅提供协议参考，不作为链接依赖。

## 目标

将 Extended 公共市场数据记录到采集 actor 已使用的同一组 Nautilus 规范数据族中：

- `instruments`
- `order_book_deltas`
- `trades`
- `mark_prices`
- `index_prices`
- `funding_rates`

支持范围为只读市场数据，不包括订单签名、账户流、执行、RFQ 交易、私有数据、BBO 或 K 线。

## 协议事实

公共 API 文档通过 v1 流定义载荷语义。官方 Python SDK 通过 RPC v2 端点 `wss://api.starknet.extended.exchange/stream.extended.exchange/v2/rpc` 公开相同的数据族：

| 数据族 | RPC v2 订阅 | 文档规定的频率 | 采集决策 |
|---|---|---:|---|
| 完整 L2 | `scope = "orderbooks"`, `depth = "full"` | 100 ms | 主要 L2 路径 |
| 成交 | `scope = "trades"` | 场所推送 | `TradeTick` |
| 标记价格 | `scope = "prices"`, `type = "mark"` | 变更时 | `MarkPriceUpdate` |
| 指数价格 | `scope = "prices"`, `type = "index"` | 变更时 | `IndexPriceUpdate` |
| 资金费率 | `scope = "funding-rates"` | 场所推送 | `FundingRateUpdate` |

完整订单簿以快照开始，在快照之间发出增量，并约每分钟再次发布快照。在 RPC v2 中，`seq` 在整个多路复用连接上单调递增，而非每个订阅各自递增。缺口或乱序值会使该连接代失效。

来源：[Extended API 文档](https://api.docs.extended.exchange/)。

## SDK 与文档的权威范围

实现根据各来源的实际适用范围使用它们，而不将所有 SDK 视为可互换：

| 来源 | 在本项目中的用途 | 边界 |
|---|---|---|
| 官方 API 文档 | v1 URL、消息类型、载荷字段语义、频率和订单簿重连规则 | 权威载荷契约 |
| 官方 Python SDK (`x10xchange/python_sdk`) | RPC v2 端点、选择器、信封、生命周期意图和 REST 模型 | 权威 v2 线协议参考；不复制其生命周期实现和便捷订单簿辅助工具 |
| 官方 TypeScript 示例 (`x10xchange/examples`) | REST 市场模式、订单构造和签名示例 | 没有完整公共市场数据 WebSocket 客户端；不是流适配器依赖 |
| 旧版本地 Rust Extended 工作区 | 交叉核对 REST 命名和旧协议假设 | 仅作 REST 参考；绝不作为 crate 依赖 |

官方 Python SDK 可用于比较生命周期行为。其 v1 客户端为每个主题打开一个连接，并将重连所有权留给调用方。其 RPC v2 客户端多路复用主题、保留订阅意图并在重连后重新订阅。SDK 未声明任一客户端已弃用，也未推荐其中一个优于另一个。

SDK 的 `OrderbookQuantityModel` 仅公开 `p/q`，其便捷辅助工具会为增量累加 `q`。这不足以进行无损采集，因为官方线协议契约还公开 `c`；因此 Rust 适配器直接解析线协议信封并记录文档规定的绝对档位数量。在启用实时采集前，使用固件覆盖这一差异。

最新检查的官方分支报告 SDK 版本为 2.6.0。其 RPC 测试面覆盖基本的 K 线订阅/消息/退订流程，但不覆盖重连、序列缺口、多主题排序、替换失败或过期响应。因此 SDK 对端点、选择器和信封形状具有权威性，但不能逐字照搬其可靠性实现。尤其是，Rust 适配器不得复制以下 SDK 行为：

- 在全局序列状态完成串行化之前，以独立异步任务分派每一帧；
- 在用于解析这些结果的接收循环运行前，等待重新订阅 RPC 结果；
- 在序列中断回调后继续分派当前帧；
- 一次重新订阅尝试失败时移除期望订阅；
- 在场所确认前丢弃本地退订意图；
- 记录解析/处理器失败后继续使用同一连接代。

## 传输决策：仅 RPC v2

适配器仅实现官方 SDK 的 RPC v2 公共流，不实现 v1 回退，也不公开用户可选的传输开关。Extended 当前未说明推荐哪种公共传输，也未说明 v1 已弃用；适配器根据 SDK 和主网证据选择 RPC v2：

- 一个连接覆盖全部五个所需数据族，减少长期运行的多市场记录器的套接字/任务数量；
- 官方 Python 客户端确认 RPC v2 围绕保留订阅意图和重连协调而设计，而 Nautilus 提供此处采用的更强实现原语；
- 连接级序列为订单簿、成交、价格和资金费率事件提供统一完整性信号；
- 主网 RPC v2 载荷符合 v1 载荷语义，并在对比探测中重建出相同的 BTC-USD 订单簿；
- 只维护一种传输，使适配器只有一个订阅注册表、一种重连模型和一套固件。回退机制不能在记录期间静默切换序列语义。

代价是恢复范围更大：一个连接缺口可能遗漏任意多路复用主题，因此适配器必须重启连接代，并阻断每个已订阅订单簿，直到其新快照到达。成交和价格事件无法由该快照回填；该缺口会被记录为健康状态不连续，供下游排除。

RPC v2 尚未在公共 API 参考中说明。因此官方 Python SDK 是端点、选择器和信封形状的权威来源，而公共 v1 文档仍是载荷字段和订单簿语义的权威来源。SDK 重连代码是预期行为的证据，而非可靠性实现。实时固件和契约测试保护这一边界。

## RPC v2 线协议契约

物理端点为：

```text
wss://api.starknet.extended.exchange/stream.extended.exchange/v2/rpc
```

升级请求使用官方文档要求的标准 Nautilus `User-Agent`。公共主网 REST 和 RPC v2 探测在无账户凭据时成功，因此首个纯数据配置不提供 API 密钥或私钥配置面。以后可添加私有/账户支持的凭据，而无需改变公共主题标识。

服务器每 15 秒发送 WebSocket 协议 Ping 帧，并期望在 10 秒内收到 Pong。Nautilus WebSocket 传输处理这些控制帧；它们绝不会传给 RPC 解析器，也不消耗 `seq`。适配器不添加相互竞争的文本心跳。它启用 45 秒死节点超时，可容忍两次服务器 ping 缺失。它不启用统一的应用数据空闲超时，因为有效的仅资金费率或仅标记价格订阅可能合理地长时间静默。相反，每个就绪订单簿都有 90 秒流过期截止时间，长于文档所述约一分钟的周期快照频率；超时将恢复整个连接代。

控制请求使用类 JSON-RPC 信封，包含客户端生成的字符串 `id`、`jsonrpc = "2.0"`、方法和可选参数。适配器所需的支持方法为 `subscribe`、`unsubscribe`、`ping` 和 `list-subscriptions`。成功的订阅响应包含规范订阅 ID；退订仅按请求 ID 关联。若退订响应也包含订阅 ID，则必须匹配待处理的规范主题；官方 SDK 契约也允许缺少该字段。

| 逻辑数据族 | 选择器 | 规范订阅 | 流类型 |
|---|---|---|---|
| 完整 L2 | `orderbooks`, market, `depth = "full"`, `rfqOnly = false` | `orderbooks.BTC-USD` | `ORDERBOOKS.SNAPSHOT` / `ORDERBOOKS.DELTA` |
| 成交 | `trades`, market | `trades.BTC-USD` | `TRADES` |
| 资金费率 | `funding-rates`, market | `funding-rates.BTC-USD` | `FUNDING_RATES` |
| 标记价格 | `prices`, `type = "mark"`, market | `prices.mark.BTC-USD` | `PRICES.MP` |
| 指数价格 | `prices`, `type = "index"`, market | `prices.index.BTC-USD` | `PRICES.IP` |

流数据信封包含 `type`、`data`、`ts`、`seq` 和 `subscription`。控制响应不参与流序列。适配器先解析显式 `{ id, error }` 响应，再解析成功的 `{ id, result }` 响应，最后解析流数据信封。

在改变期望意图前，本地验证选择器值。这一点很必要，因为主网探测接受了有效请求，但在有限测试窗口内未响应无效订单簿深度。每个控制请求还有绑定 epoch 的超时；超时或写入完成情况不明确时，绝不提交新的实时状态。

## Nautilus 适配器对齐

实现直接使用持续维护的 Nautilus 网络和订阅原语，同时在正确范围内借鉴 Binance 订单簿恢复不变量：

| Nautilus 原语或模式 | Extended 用法 |
|---|---|
| `WebSocketClient::epoch_builder` | 每个入站帧携带拥有它的传输 epoch；丢弃过期 epoch 帧 |
| `WebSocketReconnectHandle` | 全局序列/解析/队列失败请求一次传输替换；重复请求自然合并 |
| `send_text_on_connection` | 订阅、退订和控制请求属于一个 epoch，绝不会自动重放到替换套接字 |
| `SubscriptionState` | 期望、待订阅、已确认、待退订和引用计数保持分离；重连按确定性顺序重放期望主题 |
| `SnapshotGate` / `PendingSnapshot` | epoch 绑定的订阅写入进行中时，门控阻止接受快照；独立 RPC 状态要求匹配 ACK，并为缺失快照计时 |
| Binance `BookSyncTracker` 不变量 | 串行执行验证、门控转换和规范事件发出，使替换快照不能与旧增量交错 |
| Binance `BookRecovery` 不变量 | 恢复只有一个所有者、尝试次数有界，过期工作无法接受/判定较新连接代失败 |

不复用 Binance 的具体 `BookSyncTracker` 和 `BookRecovery` 类型。Binance 通过缓冲差异并衔接 REST 快照来恢复单个订单簿；Extended v2 恢复整个 RPC 连接并接收权威 WebSocket 快照。因此 Extended 的对应方案是一个连接恢复状态加每订单簿快照门控，而非每个订单簿一个独立恢复任务。

实现应针对本仓库固定的 Nautilus 修订版本审查以下上游源码区域：

| 上游源码 | 复用或改造的契约 |
|---|---|
| `crates/network/src/websocket/client.rs` | 连接 epoch、重连句柄和 epoch 绑定控制写入 |
| `crates/network/src/websocket/subscription.rs` | 期望/已确认/待处理订阅所有权及引用计数 |
| `crates/live/src/book/snapshot.rs` | 快照门控和待处理快照超时语义 |
| `crates/live/src/book/recovery.rs` | 单一恢复所有者、有界恢复和过期工作拒绝 |
| `crates/adapters/binance/src/book/sync.rs` | 串行验证、同步和发布 |
| `crates/adapters/binance/src/book/recovery.rs` | 恢复尝试所有权；不采用 Binance 的 REST 快照算法 |

这是语义比较，而非源码复制。Extended 选择器、全局序列、重放行为和快照规则仍为场所特有。

规范数据遵循与 Binance 相同的解析器约定：

- 快照发出一个经检查的 `OrderBookDeltas` 批次，包含带 `F_SNAPSHOT` 的 `CLEAR + ADD` 行，且仅最后一行额外添加 `F_LAST`；
- 增量发出绝对 `UPDATE` 或零大小 `DELETE` 行，最后一行带 `F_LAST`；
- 价格和数量按品种精度直接从十进制字符串解析，绝不经过 `f64`；
- 一个场所帧仍是一个 `OrderBookDeltas` 队列项，包括含数千档位的快照，避免档位作为独立消息淹没记录器队列；
- 适配器仅发出规范 Nautilus 数据。`CatalogCaptureActor` 拥有 Parquet 策略，绝不参与场所恢复。

## 状态所有权

| 状态 | 完整标识 | 生命周期和重置 |
|---|---|---|
| 传输 | 数据客户端 + 连接 epoch | 由 Nautilus WebSocket 重连替换；旧 epoch 无法再发布 |
| 全局流序列 | 连接 epoch | 从零开始并随每个流数据帧推进；重连时丢弃 |
| 期望订阅 | 数据族 + 市场 + 配置档 | 重连后保留；仅在最后一个本地所有者退订后移除 |
| 待处理 RPC 请求 | 连接 epoch + 请求 ID + 操作 + 主题 | 由匹配的 ACK/错误/超时完成；过期 epoch 响应无法改变当前状态 |
| 订单簿就绪状态 | 品种 ID + 连接 epoch | 仅在当前 epoch 的订阅 ACK 和权威快照到达后开放 |
| 成交重放去重 | 品种 ID + 场所成交 ID | 重连后保留以抑制重放；最终退订或客户端关闭时移除 |
| 品种元数据 | 规范 `InstrumentId` | 由 HTTP 引导加载，并独立于套接字连接代刷新 |

代码使用类型化的 `ExtendedTopic { family, market, profile }` 作为逻辑标识，并只派生一次规范线协议字符串。`SubscriptionState::new('.')` 跟踪该字符串以进行确认和引用计数；解析器通过随已确认订阅保留的类型化主题路由，而非重新解析任意入站字符串。

适配器在一个所有者任务上处理连接状态。解析工作可以使用辅助工具，但状态变更和事件发布在该任务上保持有序；序列验证周围不会为每帧生成任务。

## 最快通道策略

记录器使用一个 RPC 连接，并按请求的市场订阅，首个版本不使用全市场选择器。这在保留全局连接序列的同时，使场所标识、订阅所有权和 catalog 分区保持明确。

记录器仅订阅完整 L2 流，不订阅 `depth=1`：该通道是更快的 BBO 快照，但不是重建订单簿所需的 L2 数据。它不对 RPC v2 订单簿帧限流或聚合；每个接受的场所增量均作为一个规范批次发出。

对于需要可执行深度的市场：

```toml
[[capture.book_deltas]]
instrument_id = "BTC-USD-PERP.EXTENDED"
book_type = "L2_MBP"
```

## 订阅和连接代生命周期

一个处理器任务拥有 RPC 请求关联、全局序列验证、订阅状态和路由。生命周期如下：

1. 根据品种缓存验证数据族、市场和配置档。
2. 在 `SubscriptionState` 中添加本地引用。仅第一个引用创建物理订阅意图；后续消费者共享该主题。
3. 关闭订单簿快照门控，分配单调递增的请求 ID，记录 `(epoch, request_id, operation, topic)`，然后通过 `send_text_on_connection` 发送。仅在绑定该 epoch 的写入成功后开放门控；这与 Nautilus 的 `SnapshotGate` 承担相同的传输排序作用，并非 RPC 确认。
4. 仅接受来自所属 epoch 和请求 ID 的 ACK。返回的订阅字符串必须等于预期规范主题，之后才能执行 `confirm_subscribe`。写入成功但没有此 ACK 仍属于未确认状态。
5. 订单簿仅在匹配的 ACK 和首个有效当前 epoch 快照均到达后就绪。仅订阅 ACK 绝不表示订单簿已同步。未确认主题的流数据帧会使连接代以关闭方式失败，而非加入无界的 ACK 前缓冲区。
6. 移除非最终引用不会改变线协议状态。移除最后一个引用会标记待退订，并立即抑制该主题的后续路由。仅当主题仍为零引用时，场所 ACK 才完成清理；重新订阅会使旧退订 ACK 过期，并保留恢复后的主题和数据族状态。
7. 订阅遭拒或超时会保留期望意图，等待有界恢复。退订遭拒会保留待清理状态，而不会恢复已不存在的所有者。
8. 重连递增传输 epoch，放弃旧待处理请求，将已确认状态重置为待处理的期望主题，关闭每个订单簿门控，并重置全局序列。在发送并等待绑定 epoch 的重新订阅请求之前，先建立活动接收所有者。
9. 每个成功 ACK 提交对应主题的实时状态。RPC v2 `list-subscriptions` 与官方 SDK 一致，仍是显式诊断操作；不会插入高吞吐量启动或重连路径。

再次订阅同一主题时，官方服务器会替换现有订阅。主网测试确认，重复订阅订单簿会产生另一个完整快照。因此适配器绝不将重复订阅用作保活或恢复捷径；引用计数和请求关联会防止意外替换。

配置档变更是相互竞争的语义，而非扩展。首个适配器切片仅支持完整 L2，因此在订单簿已被拥有时请求其他深度会被拒绝，而非静默替换实时主题。

## 订单簿语义

RPC 套接字拥有连接序列状态，每个请求的订单簿拥有一个快照门控：

```text
generation
last_connection_seq
book_gates: instrument_id -> AwaitingSnapshot | Ready
```

状态机如下：

1. 新 RPC 连接的首个流数据帧必须具有 `seq = 0`。官方 SDK 说明序列从零重新开始。主网探测观察到 `seq = 0`，但该帧可属于任意已订阅数据族；在多市场探测中，它是 ETH 成交重放，而非订单簿快照。
2. 此后每个流数据帧，无论属于哪个订阅，都必须具有 `seq = last_connection_seq + 1`。每主题缺口是预期行为，不得解释为数据丢失。
3. 全局重复、跳号或乱序序列会在帧路由到数据族解析器前使整个连接代失效。
4. 已确认订阅的场所快照使用规范 `CLEAR + ADD levels` `OrderBookDeltas` 批次重置 Nautilus 托管订单簿，携带快照标志，并将该订单簿从 `AwaitingSnapshot` 转换为 `Ready`。
5. 快照使用 `q` 作为绝对数量；尽管文档示例包含 `c`，当前主网快照会省略它。增量必须同时携带有符号变化量 `q` 和绝对数量 `c`；适配器使用 `c` 作为 Nautilus 档位数量。零 `c` 转为 `BookAction::Delete`，正 `c` 转为绝对 `BookAction::Update`。
6. 连接序列是传输完整性信号，重连后重置为零。因此不得将其复制到 Nautilus 规范订单簿序列中。适配器为每个品种发出的 `OrderBookDeltas` 维护单调递增序列；一个批次中的每一行均携带该序列，批次以 `F_LAST` 结束。
7. 空增量会消耗其有效连接序列，但不发出订单簿批次。绝不能将其转换为 `CLEAR`。
8. 错误订阅、错误市场、畸形载荷、增量缺少 `c`，或该品种快照前出现订单簿增量，都会使连接代以关闭方式失败。无效帧不会转发给采集 actor。
9. 重连会启动新连接代、重新订阅期望主题，并等待每个订单簿的新快照后再转发其增量。每个新快照均记录在 `order_book_deltas` 中，其规范订单簿序列大于重连前发出的最后一个事件。
10. 解析器使用 `OrderBookDeltas::new_checked`（或当前等效项），并在发出前验证品种标识、方向、价格/大小精度、非负数量和批次终止。畸形帧以关闭方式失败，不会成为部分批次。

RPC 确认和错误不携带流数据序列，需单独处理。流帧在任何异步数据族分派前，按套接字接收顺序进行序列检查和解析；客户端不得生成无序的每帧工作，使全局状态乱序推进。

场所约一分钟一次的快照与记录器在每小时分段边界生成的快照是不同事件。前者属于源流，并取得下一个规范的每品种序列。后者是 Nautilus 托管订单簿的合成重放检查点，可以复用托管订单簿序列。RPC v2 全局序列连续性由实时适配器在数据族路由前验证，但不存入标准订单簿序列字段，因为它是连接全局的，且在重连后重置。Catalog 重放验证检查递增的规范订单簿序列和合法的 `F_SNAPSHOT` 重置。合成分段快照也是合法的重置边界。

适配器不得请求 REST 快照后将其拼接到实时序列中。REST 订单簿数据仅用于探测/引导；WebSocket 快照是实时序列连接代的权威来源。

## 品种标识

初始范围是来自 `GET /api/v1/info/markets` 的活跃非 RFQ 永续市场：

```text
Extended market: BTC-USD
Nautilus symbol: BTC-USD-PERP
Nautilus id:     BTC-USD-PERP.EXTENDED
```

品种元数据提供价格精度、大小精度、增量和规范货币。WebSocket 解析器必须从 HTTP 引导填充的共享不可变/读多写少缓存中解析品种；不得在每帧上重新获取元数据。

对于 BTC-USD 主网，市场和资产端点报告基础资产 `BTC` 和抵押资产 `USD`。USD 资产在链上对应底层 USDC 合约，但场所 API 标识仍为 `USD`。因此 Nautilus 品种使用 `BTC` 作为基础货币，`USD` 作为报价/结算货币；适配器不得硬编码结算货币或将其重命名为 `USDC`。

价格精度/增量来自 `minPriceChange`；大小精度/增量来自 `minOrderSizeChange`。`assetPrecision` 和 `collateralAssetPrecision` 描述资产，不能替代订单增量。首个切片仅接受 `type = PERPETUAL`、`active = true`、`status = ACTIVE` 和 `isRfq = false`。

品种刷新可以替换现有 ID 的元数据并发出 `Instrument` 事件。不得向永续合约采集计划静默添加现货或 RFQ 品种。

## 数据保真度决策

| 数据族 | `ts_event` 来源 | `ts_init` 来源 |
|---|---|---|
| 订单簿 | 信封 `ts` | 每个接收帧读取一次 Nautilus 时钟 |
| 成交 | 行 `T` | 每个接收帧读取一次 Nautilus 时钟 |
| 资金费率 | `data.T` | 每个接收帧读取一次 Nautilus 时钟 |
| 标记/指数价格 | 正数 `data.ts`，否则信封 `ts` | 每个接收帧读取一次 Nautilus 时钟 |

所有数值线协议值均从字符串或类型化 JSON 整数解析为精确的 Rust/Nautilus 领域值。信封和行时间戳会检查从非负毫秒到纳秒的转换；无效值会使连接代失败，而非静默回退，但上述显式标记/指数价格零时间戳规则除外。

### 成交

发出标准 `TradeTick`，包含场所成交 ID、方向、价格、数量、事件时间戳和接收/初始化时间戳。Extended 还公开 `TRADE`、`LIQUIDATION` 和 `DELEVERAGE` 等成交类型值。`TradeTick` 不保留该分类。以后可通过选择启用的自定义数据族记录原始成交信封，但首个标准采集默认不应重复每笔成交。

RPC v2 会在订阅时重放近期成交。主网测试返回一个升序的 50 行批次，第二个全新连接准确重放了相同的 50 个成交 ID。因此适配器拥有有界的每品种 `TradeReplayState`：

- 冷订阅的首个批次用于填充近期 ID，不发出；
- 重连后，首个重放批次仅按场所事件顺序发出上一连接代未保留的 ID；
- 后续批次也抑制完全相同的 `(instrument_id, trade_id)` 重复项；
- 近期 ID 集合在重连后保留，但在最终退订或关闭时移除；
- 重放耗尽不能证明长时间中断期间的数据完整，因此全局序列中断仍会标记数据质量不连续。

场所成交 ID 是 JSON 整数，当前约为 `2.1e18`，超过 IEEE-754 双精度数的精确范围。它们直接反序列化为整数，再转换为 `TradeId` 文本，不经过任何浮点中间值。`BUY` 和 `SELL` 表示吃单方方向，并映射为相应的 Nautilus 主动方方向。条目字段 `T` 而非信封 `ts` 用作 `TradeTick.ts_event`。

### 资金费率

从公共资金费率流发出 `FundingRateUpdate`。资金费率仅适用于永续合约。文档所述流包含实际应用于每小时资金费用的费率，尽管费率每分钟计算一次。它不是预计下一期资金费率的数据源。`data.T` 是事件时间戳，`data.f` 解析为精确十进制数。历史资金费率是单独的 REST 路径，不属于实时公共记录器。主网 RPC v2 测试观察到准确的流类型 `FUNDING_RATES` 及文档所述 `{m, f, T}` 载荷；适配器将该帧保留为解析器固件。

### 标记价格和指数价格

当 `data.ts` 为正数时使用它，否则回退到信封 `ts`。当前主网标记价格帧携带 `data.ts = 0`，而指数价格帧携带有效计算时间。保留本地接收时间作为 `ts_init`，且交易所与主机时钟存在偏差时不钳制场所事件时间。时钟偏差是健康指标，而非重写源时间的理由。

### Ticker 和未平仓量

当前公共 WebSocket 契约未定义单独的 ticker 或未平仓量流。成交、标记价格、指数价格和资金费率是此集成的规范实时数据族。市场统计和未平仓量历史是 REST 数据，特意排除在范围外，不会虚构为伪 ticker 通道。

## 仓库结构

添加一个小型功能门控适配器 crate，而非将场所协议代码放入 CLI：

```text
crates/nautilus-extended/
├── Cargo.toml
└── src/
    ├── lib.rs
    ├── common.rs
    ├── config.rs
    ├── data.rs
    ├── factories.rs
    ├── http.rs
    └── websocket/
        ├── mod.rs
        ├── messages.rs
        └── parse.rs
```

`websocket/mod.rs` 拥有连接 epoch、全局序列、RPC 请求关联、订阅生命周期、快照门控和重连处理。`messages.rs` 仅拥有线协议信封和类型化主题/请求标识；`parse.rs` 将场所载荷转换为规范 Nautilus 数据。适配器保留在这三个面向生命周期的模块中，直到其行为规模足以证明进一步拆分的合理性。

公共名称遵循持续维护的适配器约定：`ExtendedInstrumentProviderConfig`、`ExtendedDataClientConfig`、`ExtendedHttpClient`、`ExtendedDataClient` 和 `ExtendedDataClientFactory`。`lib.rs` 重新导出 runner 使用的公共构造接口。场所协议代码绝不依赖 `catalog-capture-*`；记录器只是适配器的一个消费者。

当前适配器特意不提供执行、签名、账户、K 线、BBO 或 Python 绑定接口。CLI 在 `venue-extended` 后链接该 crate；`all-venues` 包含它，而精简生产构建可以显式选择它：

```bash
./scripts/cargo.sh build --release -p catalog-capture-cli \
  --no-default-features --features venue-extended
```

CLI 添加内容仅限：

- `VenueRuntimeConfig::Extended { id, environment }`；
- `kind = "extended"` 解析和验证；
- 在 `LiveNode` builder 中注册 `ExtendedDataClientFactory`；
- Extended 示例和一个仅公共数据、功能门控的集成测试。

## 失败、重连和关闭

实现为每个配置的 Extended 数据客户端使用一个 RPC v2 连接，不提供 v1 回退。Nautilus WebSocket epoch 是物理连接所有权的唯一权威来源。

传输丢失使用 Nautilus 自动重连，并采用指数退避和抖动。替换 epoch 会重置全局序列和实时 ACK 状态，但保留期望订阅和成交重放去重。序列缺口、未知订阅、载荷/类型不匹配、解析器失败或缺少订单簿快照等协议失败会请求一次显式重连，并拒绝旧 epoch 的其余内容。

订单簿快照等待使用显式的十秒超时。协议失败会将当前 epoch 标记为失败，并请求 Nautilus 进行一次替换；该 epoch 的重复请求会合并。初始连接采用有界重试策略，而连接成功后的普通网络不可用遵循 Nautilus WebSocket 重连策略，并可在进程监督器策略下继续重试。每个有效快照或增量都会重置对应就绪订单簿的过期截止时间；最终退订、重连和关闭会取消旧截止时间所有者。

入站交付有界。epoch 处理器使用有界原始帧队列；溢出属于连接代失败，会请求重连而非静默丢帧。WebSocket 还设置显式最大消息大小，并为观察到的完整订单簿快照留出余量。完整快照作为一个规范批次发出，因此 catalog 入口队列看到的是一个条目，而非每个档位一个条目。

关闭时先停止接受订阅，再取消处理器所有者、待处理 RPC 等待者、快照截止时间和恢复工作，最后关闭套接字。旧 epoch 和迟到 ACK 在关闭后无法发布或重新填充状态。不会有脱离数据客户端的重连任务继续存在。

初始资源边界特意保持较小且明确：

| 边界 | 初始值 | 失败行为 |
|---|---:|---|
| 原始入站帧 | 256 | 将连接代标记为不健康并重连 |
| WebSocket 消息大小 | 2 MiB | 拒绝帧并重连 |
| 死节点超时 | 45 seconds | 没有任何帧（包括 Ping/Pong）到达时重连 |
| 就绪订单簿过期 | 90 seconds | 一个期望订单簿没有发出数据时重连 |
| 订单簿快照等待 | 10 seconds | 重连并在恢复预算内重试 |
| RPC 请求超时 | 10 seconds | 保持期望状态待处理；不声称已 ACK |

观察到的 BTC-USD 快照约为 169 KiB、约 6,000 个档位，因此该帧限制在不允许无界分配的同时留有大量余量。只有测量显示实际部署需要时，才应将这些常量变为配置。

## 协议验证

原始帧固件覆盖连接全局排序、重复的初始成交重放、重复订阅导致的订单簿替换和精确的大成交 ID。快照档位与增量保留各自不同的线协议形状。场所时间戳可能领先本地摄取时间，不得钳制。短期协议探测确定线协议语义；无人值守稳定性需要单独的浸泡和恢复检查。

## 验证契约

回归和实时验证契约仍为：

- 市场到品种的标识和精度；
- 精确的 RPC 选择器、规范主题 ID 以及 ACK/错误关联；
- 协议 Ping/Pong 不计入 RPC 序列和应用数据路由；
- 死节点超时和每订单簿过期配置；
- 两个本地所有者只产生一次物理订阅，且仅最终释放才产生退订；
- 过期 ACK 和旧 epoch 数据无法改变当前连接代；
- 匹配订阅 ACK 前到达的流数据以关闭方式拒绝；
- 重连在等待重新订阅 ACK 前启动接收所有者；
- 重新订阅失败时保留期望意图，以进行有界重试；
- 订阅/退订 ACK 主题不匹配会导致协调失败；
- 快照标志和 `CLEAR + levels` 重建；
- 快照绝对 `q`，以及增量绝对 `c` 与有符号变化量 `q`；
- 数量为零时删除；
- 忽略空增量且不清空订单簿；
- 第二个周期快照重置托管订单簿；
- 接受来自非订单簿主题的初始 `seq = 0`；
- 接受跨多个市场和数据族交错的全局序列；
- 全局 `seq + 1` 连续时接受每主题序列缺口；
- 拒绝全局重复、缺口和乱序序列；
- 未知主题、主题/载荷市场不匹配和解析器失败会在后续旧连接代事件可以发布前请求重连；
- 重连代要求每个期望订单簿均有新快照；
- 重复物理订阅会在 mock 中产生替换快照，因此引用计数测试不会空洞地通过；
- 抑制冷启动成交重放、对重连重放去重，并按事件顺序发出未见成交；
- 精确保留大于 `2^53` 的成交 ID；
- 标记价格 `data.ts = 0` 回退到信封 `ts`，且不钳制到 `ts_init`；
- 资金费率时间戳/费率映射；
- 有界原始队列溢出成为健康/重连失败。

实时探测应短时间、有界地记录一个选定永续合约，然后使用现有 Rust `validate-order-book` 命令证明：

```text
snapshot batches > 0
source sequence strictly increases per instrument
connection-level sequence gap metric remains zero
every desired subscription receives its matching ACK
forced reconnect yields one fresh snapshot per desired book
trade replay creates no duplicate TradeTick IDs
ParquetCatalog read succeeds
OrderBook::apply_deltas succeeds
final book is non-empty when the venue stream supplied levels
```

资金费率路径还需要运行足够长的时间，以观察至少一个真实的每小时事件。多市场验证必须保持相同的订阅和重放不变量。

## 支持范围

该 crate 实现精确 RPC 模型、公共数据族、原生生命周期集成、CLI 功能和 BTC 采集配置档。操作验证必须覆盖强制重连协调、快照替换、catalog 回读，以及足以观察实际事件的资金费率窗口。私有账户流和执行不属于此公共采集契约。
