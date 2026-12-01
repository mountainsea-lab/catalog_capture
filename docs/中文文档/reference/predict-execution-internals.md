# Predict 执行内部机制

本参考介绍组件所有权和运行时行为。受支持的命令和场所语义由[适配器契约](../predict-execution-adapter-design.md)定义。可复现检查和来源沿袭见[验证参考](predict-validation.md)及[测试指南](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-predict/tests/README.md)。

## 组件装配

```text
HTTP / WebSocket DTOs
        |
HTTP collection + parse + immutable context + fill evidence
        |
Orders | Wallet | Account | Reports
        |
Lifecycle + maintenance + PredictExecutionClient
        |
Native Engine / Cache / Portfolio -> strategy callbacks
```

| 组件 | 职责 |
| --- | --- |
| http/collect | 具有明确范围和页数限制的完整、有界原始分页 |
| parse | 纯钱包/REST 转换、精确单位和协议身份验证 |
| context | 面向异步工作线程、派生自 Native 的不可变订单和报告视图 |
| fills | 已确认的原始执行、排队交付和临时结算通知 |
| orders | 命令验证、签名哈希关联、提交和移除 |
| orders/routing | 将签名哈希与数字 REST ID 关联 |
| wallet | 使用已确认的钱包事实并交付 Native 事件/报告 |
| account | 收集链上现金和 OPEN 订单，然后投影 Native 预留 |
| reports | 收集并准备目标、批量、成交和持仓报告 |
| metadata | 准备市场定义和合约签名 nonce |
| observations | 账户/策略范围的自定义数据载荷 |
| lifecycle | 拥有连接代际、观察者、认证和关闭过程 |
| maintenance | 分派 Native 查询意图并淘汰镜像上下文 |
| mod.rs | 实现 Native 客户端接口并装配组件 |

Native 拥有订单转换、持仓、风险、报告应用、恢复调度和保留。命令产生场所写入；报告收集产生供 Native 应用的观察。REST 和钱包成交均通过同一证据所有者。

## 状态所有权

| 状态 | 键和所有者 | 更新和淘汰 |
| --- | --- | --- |
| 订单和持仓 | Native Engine/Cache/Portfolio | Native 在发布策略回调前应用事实 |
| WorkerOrder 和 ReportContext | 客户端订单 ID、签名哈希或查询范围；context | Native 观察者提供不可变视图；所有者清除控制淘汰 |
| 待处理提交和查询意图 | 客户端订单 ID；orders::OrderRequests | 命令在传输前注册所有权；终态 Native 观察将其淘汰 |
| 数字 REST 路由 | 签名哈希；orders/routing | 创建回执和独立报告提供数字移除 ID |
| 原始/排队执行 | 交易 ID 和签名哈希；fills::FillEvidence | REST/WS 共享验证和去重；淘汰要求已应用且所有权已解析 |
| 现金基线和预留 | 账户/环境、区块和钱包 epoch；account | 单个收集器更新远程事实；Native 预留变更更新本地投影 |
| 签名输入 | 工具定义或验证合约；metadata | 后台准备写入值；提交读取值；显式客户端设置重置 nonce |
| 自定义数据 | 账户和策略；observations | 通过 Native 数据通道发布不可变载荷 |

客户端 ID 和哈希索引共享相同的 WorkerOrder 对象。Native OrderContext 提供通用不可变条款；Predict 添加核心线程之外所需的已应用成交、原始报价意图和结算事实。open/inflight 标志保留 Native 模拟语义；closed 状态派生自 OrderStatus。

一个账户收集器处理定期刷新和显式 QueryAccount。IO 期间到达的请求在该收集器上保持待处理。HTTP/RPC 被占用时，本地预留投影仍会继续。只有预留变更才推进 resource_revision；短暂的订单状态变更不会触发现金读取。显式查询允许在钱包中断期间进行经认证的读取，而定期读取则要求钱包 ACK。

## 任务和截止时间

客户端的 Native TaskGroup 拥有代际准入、取消和有界关闭。最多四个长时间运行的任务具有独立 IO 生命周期：

| 任务 | 职责 |
| --- | --- |
| 钱包执行 | 使用已确认的订单和结算事实 |
| 账户报告 | 串行化定期和显式现金/OPEN 收集 |
| 签名元数据 | 启用提交时准备市场输入和缺失的 nonce |
| 认证 | 配置认证签名者时续期即将过期的 JWT |

Submit、cancel 和 QueryOrder 使用有界的一次性工作线程。工作线程拥有其请求截止时间和结果处理；Native 拥有报告收集调度和核心线程终结。场所拒绝、未发送命令和已传输但结果不明确的写入保持为不同结果。交易命令不会重放。

| 调度或截止时间 | 默认值或界限 | 用途 |
| --- | --- | --- |
| Native 维护 | 可选，1 秒 | 分派待处理查询并进行有界清理；空闲 tick 不发送 HTTP |
| 账户刷新 | 30 秒；可配置为 1..86400 | 收集外部现金变更和 OPEN 预留 |
| 市场准备 | 元数据 TTL 的一半；默认 15 秒 | 刷新市场签名输入；工具更新和钱包 ACK 也会通知它 |
| 缺失 nonce 重试 | 1、2、4 秒，上限 30 秒 | 在恢复轮次后重试缺失槽位；所有槽位有效时不设定时器 |
| WS 协议 tick | 50 毫秒 | 在本地检查 ACK、令牌过期和传输状态 |
| JWT 续期 | 剩余生命周期的 80%；重试 1..30 秒 | 续期认证并发布替换凭据 |
| 命令/收集截止时间 | 默认 30 秒 | 限定包括分页在内的异步操作 |
| 因果现金重试 | 最多 5 次尝试，每次等待 1 秒 | 恢复发生变化的区块或早于已确认成交的余额快照 |
| 初始账户应用 | 请求截止时间内每 10 毫秒检查一次 | 等待 Portfolio 应用首次报告的账户 |

实时 instrument replacement 通过 Predict venue 的 Native 类型化 `InstrumentSubscription` 到达。Client 在 start/connect 时订阅，并在 stop/reset 时释放该订阅；它不依赖 LiveNode 转发 definition。初始 definition 和实时 replacement 都会更新相同的签名 metadata。没有计划 maintenance timer 时，实时 definition 还会退役 Native owner 已被清除的 mirror。
有界 instrument request 会返回当前 definition，但不会发布实时更新，也不会注册实时 orderbook context。

市场 HTTP 和 nonce RPC 在元数据任务的不同分支中运行。最多并发读取四个缺失合约；每个合约都有自己的截止时间和规范区块检查，并独立发布其缓存槽位。失效操作会唤醒空闲的重试等待。显式连接立即开始 nonce 准备，但等待账户初始化和尽力而为的市场准备，而非等待 nonce 就绪。钱包自动重连会保留有效的合约 nonce。

认证在同一任务中使用续期等待和有界退避重试进行续期。在替换凭据发布或令牌过期之前，当前钱包仍可使用。替换要求新的钱包 ACK。

公共名称 reconnect_reconciliation_interval_secs 和 with_reconciliation_clock 控制维护。Native 拥有套接字重连以及订单/持仓恢复调度。

## 传输和解析

公共 HTTP 使用统一的请求/状态/解码辅助函数。Native request_with_params 序列化类型化查询，Native Url 对类别路径段进行编码。公共目录和私有账户收集会拒绝游标循环并强制执行页数界限。私有错误处理不包含凭据和原始签名载荷。

钱包客户端装配 Native WebSocketConfig、epoch 回调、有界队列和 TaskSlot 所有权。处理程序拥有钱包订阅、ACK、令牌轮换和事实分派。传输重连和退避属于 Native。两层共享代际取消。

公共和私有解析器共享借用的 RawValue 和心跳编解码器，同时保留各自的信封要求。钱包 ACK 和账户来源会被严格验证。十进制数量保留其原始精确 token。PredictQuoteType 是共享的，HTTP 使用标题式大小写解码，钱包使用大写解码。严格的签名市场 DTO 和账户历史投影保留各自不同的必填字段。待处理结算值保留场所定义的含义；它们不会转换为订单簿份额数量或已确认执行。

目标、批量和仅场所报告共享纯转换器。签名哈希在收集边界验证，并以 B256 值进行比较。正数签名金额使用通用 Decimal-to-wei 转换。经验证的取消或过期可以在交易历史收集完成前发布；更早的 OPEN 快照无法重新打开终态订单，也无法丢弃其迟到的真实成交。

## Native API 集成

| 关注点 | API 或保留的适配器职责 |
| --- | --- |
| 批量修改 | ExecutionClient 的默认扇出将每个子项交给 Predict 的显式 ModifyDenied 路径 |
| 已提交/已拒绝事件 | ExecutionEventEmitter 提供标准事件和账户身份 |
| 经检查的事件分派 | 在没有等效的已检查 emitter API 时使用 OrderEventFactory 加 try_send_order_event |
| 自有订单查找 | ExecutionClientCore::get_order；相关字段使用有范围的缓存借用 |
| 工作线程视图 | Native OrderContext 加 Predict 的不可变执行事实 |
| 批量状态 | 捆绑的订单/成交准备保留原子级自有/外部恢复和当前持仓回溯；Native 准入并应用报告 |
| 提交连续性 | 在命令入口验证意图，在准备前验证连续性，并在注册保护下再次验证 |
| 场所身份 | 在协议边界验证 verifier、token、单位、数字 REST 路由和钱包来源 |

与维护中的适配器及官方 SDK 的比较记录在[比较依据](predict-validation.md)中。这些参考指导所有权和 API 使用；场所特定的 nonce 和结算语义仍由 Predict 负责。

## 性能和保留边界

签名和不可变快照构造在共享注册锁之前进行。任何网络 await 都不会持有这些保护。可选遥测测量账户锁等待和完整注册，包括嵌套等待和索引更新；样本在释放保护后发布。禁用遥测时不会读取测量时钟。[基准导出器](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-predict/tests/README.md#benchmarks-and-explicit-json-exporters)分别测量准备、HTTP 和回调。

钱包规范化借用已应用/排队索引。冷证据验证、大型报告终结、Native 物理清除和最终大型对象释放仍为线性成本。后台 HTTP 不会隔离 Native 核心线程上的同步终结。一次有界淘汰扫描并不保证恒定内存或严格的回调暂停上限。

清理遵循 Native 保留规则，重新检查当前所有权并保留待处理/未应用事实。大型最终引用在共享保护之外释放。凭据属于宿主；模拟场所、策略和记录器仍位于测试或基准中。生产导出项包括客户端/配置/工厂接口、协议转换器、自定义数据和可选择启用的遥测。
