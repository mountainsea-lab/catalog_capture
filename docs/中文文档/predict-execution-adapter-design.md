# Predict 适配器架构

Predict 将场所命令和经过身份验证的反馈转换为 Native 执行消息。策略、风险和投资组合策略仍由 NautilusTrader 负责。这是行为契约；[内部机制](reference/predict-execution-internals.md)描述模块所有权，[验证](reference/predict-validation.md)将可执行检查与证据关联起来。受支持的 Native API 记录在[依赖项交接文档](reference/predict-validation.md)中。

## 所有权

| 组件 | 职责 |
| --- | --- |
| Strategy | 活跃市场选择、参考价格、敞口、退出、替换及剩余库存处理 |
| RiskEngine | 配置的交易状态、频率/名义金额/资金检查及进行中的预留 |
| Native LiveNode / execution manager | 启动/运行时恢复准入、截止时间、重试及耗尽诊断 |
| Native ExecutionEngine / Cache / Portfolio | 订单转换、报告应用、余额、头寸、去重、回调及保留 |
| Predict adapter | 身份验证、签名、协议转换、身份/路由、实际费用事实及异步账户报告 |
| Host | 凭据、节点配置、持久化、监控及遥测收集 |

适配器没有账户范围的历史头寸就绪门槛、累计 BUY 预算、替换策略，也没有第二套订单/头寸账本。连接健康意味着经过身份验证且正在运行的传输。现金报告和恢复独立继续进行；其进度不会重新定义连接健康状态。

## 输入权威来源

| 输入 | 唯一所有者/入口点 |
| --- | --- |
| MARKET 参考价格及额外滑点 | Strategy SubmitOrder.params；未提供额外滑点时采用 SDK 的零值 |
| 数量/报价预算、TIF、到期时间、post-only | Native 订单字段；没有并行 HTTP 参数 |
| 敞口、替换、止损和剩余量策略 | Strategy 及配置的 Native 风险/执行算法 |
| 风险绕过、恢复范围/节奏及头寸检查 | Native 节点配置；host 原样转发，不增加额外准入规则 |
| 签名权限 | 可选 submission_signer；独立于用于只读/会话续期的 auth_signer |
| 分页、超时、元数据 TTL | 适配器协议/资源边界，而非策略风险预算 |

产品 TOML 使用 predict.submission_enabled（默认 false）；仅有凭据绝不会启用提交。Rust 配置直接注入 submission_signer；不存在单字段提交策略包装器或客户端交易策略 schema。禁用 Native 启动协调时，也会跳过 host 账户市场发现。

## 命令与身份

```text
Strategy -> RiskEngine -> ExecutionEngine -> prepared context -> sign -> create POST
CancelOrder -> cached numeric route -> remove POST -> Native event -> strategy
Wallet execution -> FillReport -> Native Engine/Cache/Portfolio -> strategy callback
Native recovery/account request -> asynchronous HTTP/RPC collection -> Native application
```

ClientOrderId 是 Native 身份。VenueOrderId 是已签名的订单哈希。数字 REST 订单 ID 仅用于端点路由，可从回执、wallet 消息或定向查找中获知。可选的路由观察不能否决原本有效的执行事实；实际路由仍会拒绝所有权冲突。

| 命令 | 映射 |
| --- | --- |
| LIMIT BUY/SELL | GTC/GTD；Native post-only；可选 LIMIT STP |
| MARKET BUY/SELL，基础数量 | GTC 或 FOK；显式策略参考价格和解析后的滑点 |
| MARKET BUY，报价数量 | Native 报价预算；GTC/FOK；解析后的额外滑点为零 |
| CancelOrder | 使用缓存路由执行一次 remove POST；仅当缺少数字路由时，才先执行一次 hash GET |
| BatchCancelOrders / CancelAllOrders | 选择自有订单、对路由分组并解释各项移除结果 |
| ModifyOrder | ModifyDenied；策略显式取消后再提交新订单 |
| BatchModifyOrders | Native 默认扇出到 ModifyOrder；每个子命令都收到 ModifyDenied，不在场所修改订单 |
| OrderList, reduce-only, IOC, LIMIT FOK, quote SELL | 不支持；不会静默转换意图 |

热提交执行本地准备和一次 create POST。它不会读取 order book、现金、OPEN、持仓、撮合历史、元数据或 nonce。冷签名输入会立即失败，并唤醒已有后台准备。检查保留所有权、协议合法性、当前定义、身份验证和任务生命周期；不会重复风险预算。已传输但结果不明确的写入会保留关联关系，绝不会自动重新提交。

### MARKET 策略输入

在 `SubmitOrder.params["market_price"]` 中提供精确十进制字符串，使用所选结果的价格。Native MarketOrder 没有价格字段。策略负责参考价格的新鲜度和可执行深度；适配器不会获取 order book。`market_order_slippage_bps` 是逐订单参数，采用 Native Hyperliquid 名称。省略表示额外滑点为零，与官方 Predict SDK 相同。不存在客户端级滑点设置。滑点只调整一次签名金额。基础份额和报价预算路径都发送 `isMinAmountOut=false`。这是内部 HTTP 协议常量，不是策略参数或计划中的订单能力。显式 `isMinAmountOut` / `is_min_amount_out` 参数会被拒绝；报价预算 BUY 通过 Native quote_quantity 表达。

对于价格 .020、数量 100 份额且滑点 100 bps 的订单，BUY 签署的条款为以最多 2.02 USDT 购买 100 份额；SELL 签署的条款为在扣费前以至少 1.98 USDT 卖出 100 份额。这些签名条款不保证有可用流动性。SDK 输入约束包括价格三位有效数字、数量五位有效数字、最小 .01 份额和最小 1 USDT 签名抵押品。执行精度独立于订单输入舍入。LIMIT 会拒绝 SDK 原本会静默截断的条款。

MARKET 上的 `TimeInForce::Fok` 映射为 `isFillOrKill=true`；GTC 则省略该字段。FOK 和 post-only 都不是 camel-case HTTP 命令参数。省略 GTC 并不确立剩余量挂单行为。MARKET 签署五分钟到期时间；LIMIT GTC 使用 SDK 的 2100 年回退值，场所 GTD 使用 Native 到期时间。签名订单到期、工具到期和恢复超时是不同概念。

### 场所 GTD 与 Native 到期管理

Predict 遵循受维护的 Lighter 适配器的 `use_gtd` 约定，以 `true` 作为向后兼容的默认值：

| 执行配置 | 场所签名到期时间 | Native 订单 |
| --- | --- | --- |
| `use_gtd=true` | 精确到整秒的 GTD 到期时间，准入时须在 120 秒以后 | 原始 GTD/到期时间 |
| `use_gtd=false` | SDK GTC 回退值，`4102444800` 秒（2100-01-01 UTC） | 原始 GTD/到期时间，包括亚秒级截止时间 |

若要进行本地管理，请显式同时设置 `PredictExecutionClientConfig.use_gtd=false` 和 `StrategyConfig.manage_gtd_expiry=true`。host 将前者公开为 `[predict].use_gtd`；它无法检查独立提供的策略配置。此模式下提交要求拥有 REST 移除权限。已过期的本地截止时间及超过场所回退值的截止时间会在提交前被拒绝。其他 TIF 保持既有语义。不会引入适配器到期循环或合成 Expired 事件。

Native 在提交时注册 `GTD-EXPIRY:<ClientOrderId>`，并在计时器触发时发送普通 CancelOrder。其框架计时器路由先于用户计时器回调。终态事件移除计时器；部分成交保留计时器。Native 在策略启动时以及相关取消拒绝/重新打开的成交事件之后，为缓存中的开放 GTD 订单恢复计时器。接受前取消会沿用 Predict 现有的延迟取消路径；不确定的写入使用 Native 查询恢复。适配器不会仅因截止时间已过就重复取消。

已知订单查询、成交恢复和账户预留检查保留原始 Native 到期时间，并且仅在显式本地管理模式下验证签名的场所回退值。Native 模式仍然严格。本地模式还接受现有订单的精确 Native 到期时间，从而允许恢复先前提交的场所 GTD 订单。启动恢复策略前，应恢复原始 Native 订单意图和相同到期策略。启动重新激活会扫描缓存的开放订单；启动前应协调仍在途的提交。若覆盖 `Strategy::on_start`，须保留 Native 重新激活逻辑。仅场所可见的回退订单无法透露其先前较短的本地截止时间。

与 Lighter 的较长场所回退值一样，本地到期依赖运行中的策略。它请求取消，而不保证在该时刻移除：移除锁、网络故障和已确认的迟到成交仍然适用。如果策略停止，Predict 的签名订单不会在本地截止时间到期。需要交易所强制到期时，请使用场所 GTD。

### MARKET BUY 报价定量

`quote_quantity=true, quantity=X` 表示最大本金预算 X USDT。在策略参考价格下，SDK value-mode 算术通过五位有效数字向下取整得出份额。签名抵押品必须可表示、至少为 1 USDT 且不超过 X。报价定量不支持正的解析后滑点。

在 Submitted 之前，Native OrderUpdated 将工作数量转换为基础份额并清除报价标志。Initialized 保留原始预算；worker 视图和重启验证复用该历史。后续订单进度使用总份额。不维护单独的预算注册表。预留使用不可变的签名预算，或保守地使用持久化的报价上限。根据一个参考价格定量不保证预算会全部消耗。参见 [SDK 与 MARKET 证据](reference/predict-validation.md)。

### Maker STP 与回执元数据

Native post-only 和 GTC/GTD 仍是普通订单字段。LIMIT 接受 `params["self_trade_prevention"]`：CANCEL_MAKER、CANCEL_TAKER 或 CANCEL_BOTH。省略会保留场所默认值；不支持 MARKET STP。STP 是签名条款之外的 HTTP 选项，无法从恢复的哈希推断。

使用无客户端选择器的 `predict_limit_order_receipt_data_type(account, strategy)` 订阅 `PredictLimitOrderReceiptUpdate`。它包含已提交选项和可选的精确移除锁截止时间。缺失表示未知；元数据是瞬态的，重启后不会重建。其投递失败不会改变执行结果。参见 [maker 契约](reference/predict-validation.md)。

### 取消

经证明确实未发送的命令会发布 CancelDenied。拒绝和场所驳回会携带发起命令 ID 作为 causation_id。

明确的 `removed` 分区或 wallet 取消会发布 Canceled，不等待成交或账户刷新。锁定窗口的 `rejected` 分区会发布 CancelRejected 并保留订单。`noop`、超时和响应丢失会使结果保持未决。仅 HTTP 200 不能证明取消。

已提交订单的取消会使用现有关联信息，直至路由/所有权可用。适配器不增加后续轮询循环。Native 恢复查询解决不确定结果。Predict 选择启用 `retain_unresolved_commands`：Native 预算耗尽会发布 `CommandRecoveryExhausted` 并保留待处理状态，而不会虚构场所取消。此选择启用要求配套 Native 实现；其他客户端保留默认行为。之后出现的实际事实或显式 Native 查询可以解决该订单。无关订单继续运行。

Rust host 可以在 Native msgbus 上订阅 `reconciliation.CommandRecoveryExhausted`，并按客户端、账户和策略筛选。此诊断不是订单事件：它终止自动重试预算，但不改变数量、已确认成交或待处理风险所有权。它不声称场所已移除订单。

## Wallet 反馈与结算

| 场所事实 | Native 效果 |
| --- | --- |
| Create 201 receipt | 路由/可选回执元数据；不声称已接受 |
| Owned Accepted | 立即 Accepted |
| Owned Canceled / Expired | 立即产生终态生命周期事件；不等待交易历史 |
| noMarketMatch / rejectedPostOnly，且无已确认/已报告成交或待处理结算 | 使用场所原因 Rejected |
| 发生含已确认/已报告/待处理执行的拒绝、任何 rejectedDuplicate 或未知原因 | 立即观察到拒绝；保留 Native 状态并请求独立订单状态 |
| Transaction Submitted / Failed | 可选结算 CustomData；不是经济成交 |
| Transaction Success | 含实际执行和费用事实的已确认 FillReport |

Native 在发布策略回调前应用事件/报告。类型化处理程序先于 `on_order_event` 运行。在类型化处理程序内发出的命令可以同步推进 Cache，因此通用观察者看到的待处理状态可能比其正在记录的事件更新。不要为了使二者相等而恢复旧状态。取消回调不声称所有成交均已到达。迟到的已确认成交在取消或工具到期后仍可应用。哈希绑定或 Native Expired 转换所需但缺失的接受事件会使用现有的排队证据。已知取消/到期和真实执行绝不会等待无关历史或账户收集。模糊拒绝本身不能证明原始订单已关闭。

存在已确认或已报告执行时，`orderNotAccepted` 不能独立证实剩余量已取消。尚未完成的 OrderTransactionSubmitted 也会在显示累计数量仍为零时阻止错误的零成交拒绝；它确认撮合意图，而非最终库存。任何 rejectedDuplicate 或无法识别的拒绝同样会保留原始订单，包括零成交的已接受原始订单。必须由独立 wallet 取消/到期或 REST 终态证据证实关闭。已确认结算仍可独立应用。

订阅 `predict_order_not_accepted_data_type(account, strategy)` 以接收 `PredictOrderNotAcceptedUpdate`。此即时观察包含原因分类、显示的累计数量及 Native 已应用数量/状态。它既不是订单终态，也不是经济成交。已知原因保留其 wire 拼写；无法识别的字符串归类为 `unknown`，而不会原样回显。重复观察可能重复此瞬态元数据，但不会重复 Native 订单或头寸事件。

现有客户端恢复计时器会合并每个受影响的客户端订单 ID，并在下一次 tick（默认一秒）发送一个普通 Native QueryOrder。它仅维护查询意图，没有并行订单状态或重试循环。Native 负责收集、应用和后续重试。显式终态会撤销排队请求。关闭会隔离计时器。禁用该计时器的 host 仍负责普通 Native 查询/协调；元数据订阅者无需管理另一套订单账本。可选元数据通道关闭不能抑制真实执行投递。

策略契约将剩余订单活动与已确认的经济执行分开。Canceled/Expired 表示订单已停止工作；并不声称库存为零或结算历史完整。PartiallyFilled 表示尚未完成的工作订单，而部分执行且剩余量已结束的订单是 Canceled，并保留其实际成交。份额费用改变净库存，而非总订单进度。之后出现的真实结算可以更新已关闭订单及其头寸。

对于已被 wallet 证据 Rejected 的零成交 MARKET，后续 REST CANCELLED 对 GTC 和 FOK 都会保留该 Native 拒绝。没有 wallet 证据时，恢复使用 Canceled，不虚构无匹配原因。这是两种终态表示之间的等价关系，与执行 TIF 无关。

官方 [wallet topic reference](https://dev.predict.fun/subscription-topics-1915507m0) 将 OrderNotAccepted 定义为拒绝并列举原因，但没有解释它们与部分结算的组合，也未说明重复拒绝是否会终止现有原始订单。SDK 1.3.8 构建/哈希/签署订单，但不提供 wallet 拒绝状态解析器。其他适配器中的 Native 兼容性无法填补这一协议空白。当前适配器显式保留不确定性，直至获得独立状态证据。

实际执行价格、流动性和费用资产/金额是权威事实。成交不会因为偏离 limit/post-only 意图或本地时钟而被丢弃。身份、签名条款、原始算术和冲突重复检查仍然保留。已确认 wallet 和 REST 成交使用 Native 报告摄取，保留其费用预检，以及对已由头寸快照覆盖的库存的抑制。

`PredictSettlementUpdate` 使用现有 DataEngine/msgbus 自定义数据路由：订阅 `predict_settlement_data_type(account, strategy)`。Submitted 可以驱动策略对冲，但没有最终费用，也不创建头寸。已确认元数据不是第二次成交。不保证跨通道顺序。可选元数据接收器故障会被记录，且不能抑制执行投递。

被拒绝的结算会记录以 Native 客户端订单和结算交易 ID 为键的恢复意图。单个 Native 时钟回调分派 `QueryOrder`；wallet 处理不会等待恢复 IO。现有查询/报告路径读取 REST 订单状态和撮合历史，包括本地已取消所有者以及为零的 REST 累计计数器。陈旧的零计数器会延迟发布，直至获得一致观察。账户刷新无法解决此意图；Native 已应用成交或经验证的 Failed 通知可以。普通策略和 Native 查询保留独立反馈。自动恢复最多有四个并发查询，每个订单尝试五次，延迟上限为 30 秒。永久证据错误会保留意图并停止自动重试。显式查询或完成排空的重连可以重试；重置不能丢弃未解决意图。标准 factory 安装 Native 时钟，包括禁用自动现金刷新时。没有时钟的自定义 host 需要显式订单查询。

在场所证据明确哪些跨阶段变化合法之前，Submitted/confirmed 字段相等性仍会被强制执行。已确认重复执行、所有权、数量和费用检查仍然严格。

### 数量佣金与精度

总份额推进订单。实际 SHARES 费用减少 BUY 收到的库存；COLLATERAL 费用减少现金收入。Native 处理数量佣金、净成本基础和 PnL。不要再次扣除份额费用的 USDT 估值。零费用和抵押品费用成交保留精确原子数量；实际执行价格不必与报价 tick 具有相同精度。参见[数量佣金](reference/quantity-commission.md)。

适配器保留原始经济证据和排队交易身份，以便在 Native 应用之前精确转换和去重。有效延续会复用不可变 Native 历史索引；冷历史/替换历史会接受完整验证。这些是协议证据，而非第二套头寸模型。排队的 wallet 成交会包括在恢复包中，因此滞后的 REST 无法否定真实成交。

具有完整定量证据的场所 FILLED 可以通过 Native 协调 OrderUpdated 将工作数量规范化为已确认总量。原始签名条款保留在历史中。这可处理一个 wei 的未匹配剩余量，而不会虚构 Canceled 事件、交易或费用。仅未知单位的 `amountFilled` 不能授权规范化。

此关闭更新在 cache 已达到 FILLED 后发布为 `OrderUpdated(reconciliation=true)`；它不会创建额外 `OrderFilled`。观察终态的策略除了成交外，还应处理普通订单事件或更新。先前投影的历史成交保留其分配和重放身份；新成交的精确精度不会改写过去的交易或费用。

## 账户与恢复

采用仅场所可见的 MARKET BUY 要求存在 FILLED 终态、完整的逐订单结算数量与 REST 和签名份额数量均匹配，且执行位于签名价格边界内。这种相等性也能在 Native 采用后保留重复报告，而无需单独的签名订单账本。这些数量不同时，不会猜测原始请求数量。活跃、已取消或大小不同的外部 MARKET BUY 仍是显式恢复错误。已知 Native 订单保留其原始命令条款和现有报告路径。

现金和 OPEN 预留由一个异步账户任务收集。周期刷新和显式 `QueryAccount` 共享其请求计数器和 collector；显式请求可在 wallet 中断期间验证经过身份验证的 REST/chain 状态。现有读取会完成或达到截止时间，之后下一次读取才开始。普通订单变化无需 HTTP/RPC 即可重新投影 Native 锁；成交请求后台现金刷新。已提交容量仍由 Native 风险负责。当来源可用时，已知 OPEN 变化使用订单本地投影；否则投影使用基线和当前所有者。Allowance 不是现金，未确认的终态不能释放真实场所预留。

Native 负责恢复调度和报告准入。Predict 实现当前 `ExecutionReportTask` 收集/最终确定 API。IO 在自有 worker 输入上运行；依赖 Cache 的最终确定在核心线程运行。目标收集可以在读取交易之前，通过 emitter 发布已经验证的终态生命周期事实。它不会从 worker 修改 Cache。报告收集绝不会因其网络等待而串行阻塞 submit/cancel 或 wallet 回调。

目标查询使用一次 order GET，并且仅在报告成交非零时查询市场范围的 matches。每个 Native QueryOrder 独立执行；较旧的历史读取不能静默消费较新的查询。查询调度和频率限制仍由 Native 负责。重叠结果使用当前 Native 所有权和标准交易去重；陈旧 OPEN 快照不能重新打开已确认取消的订单。无需第二次状态 GET 来要求场所保持不变。已应用 Native 数量加上未见过的真实交易构成累计进度；端点无需再次返回已经应用的前缀。客户端关闭会隔离迟到结果；仅 wallet 重连不会使经过身份验证的 HTTP 事实失效。

OPEN 行在其交易历史请求之前采样。如果 wallet 取消或到期在该请求期间抵达 Native，收集到的真实交易仍会应用，同时保留更新的终态。较旧 OPEN 观察不能重新打开订单或否决这些执行。冲突经济事实和不同终态断言仍是显式协调错误。

批量恢复会在获取 matches 前确定范围：OPEN 场所订单、保留的 Native 恢复订单和未到期持仓，包括仅有头寸的市场。范围为空时，不执行账户范围的历史扫描。已知订单在到期后继续进行迟到成交恢复。显式历史查询保留其请求范围。分页边界、所有权和实际经济矛盾仍是报告检查，而非账户范围的订单准入检查。

### 已准备元数据与签名

市场/费用元数据在连接、定义更新和后台刷新时准备，共享 YES/NO 上下文。TTL 为 1..=300 秒。热命令在本地读取；陈旧上下文会立即失败并请求准备。wallet 重新订阅不会使仍有效的元数据失效。

Predict nonce 是所选 verifying contract 的 `nonces(owner)`，不是时钟或工具序列。Cache 范围是客户端环境/账户加四个 exchange contract 之一。仅读取缺失条目。InvalidNonce 会在匹配条目仍等于被拒值时清除它，然后唤醒后台刷新；其他 contract 仍可使用。不猜测增量、不使用时间 TTL，也不自动重试 POST。

现有签名元数据任务启动时，nonce IO 立即在独立于账户收集和市场 HTTP 的分支中运行。显式 connect 不等待它：nonce 错误或缓慢读取不能使原本健康的账户和已确认 wallet 连接失败。只有 contract nonce 缺失的新订单会通过现有 Native 拒绝路径在本地失败，不执行 POST。在 reported mode 下仍要求首个账户基线；连接设置仍会执行现有的尽力市场准备。缺失条目在同一 nonce 分支中于 1、2、4 秒后重试，每次完成尝试后的等待上限为 30 秒。定向失效会立即唤醒它并重置延迟。所有条目均有效后，它只等待失效；市场 HTTP、其刷新节奏和账户收集都不调度 nonce 恢复。每次 RPC 尝试保留 chain 客户端配置的超时。同一恢复任务最多驱动四个并发 contract 读取。每次读取有自己的截止时间和 canonical-block 验证，随后发布该 slot，而不等待其他 contract。错误只使该 slot 保持缺失；成功及已经准备好的 slot 仍可使用。一轮恢复完成后，现有共享 backoff 才调度下一轮。准备全部四个 contract 比共享 batch 多使用六次 block GET；这些检查仅在准备或恢复期间发生，正常提交时绝不发生。自动 wallet 重连和工具退役会保留有效值；完整客户端设置会重置连接上下文。参见 [SDK 对比](reference/predict-validation.md)。

## 保留与公共数据

工具到期会终止该工具上的新交易；它不会取消订单、清除头寸或证明自动赎回已完成。静态过期库存会从交易头寸恢复中省略，而迟到执行所需的定义和自有订单仍受 Native 保留机制管理。

| 普通 Native 清除条件 | 效果 |
| --- | --- |
| 任何非终态订单，包括 Initialized/Submitted/PendingCancel | 保留定义 |
| 任何开放头寸，包括过期 dust | 保留定义 |
| 仅有终态订单和已平仓头寸 | 移除定义/市场数据；保留历史订单/头寸记录 |

不增加适配器强制清除 API 或退役注册表。有界镜像清理会跟随 Native 移除并保护排队/未应用证据。保留的旧状态不是新市场的账户范围门槛；真实共享现金预留仍属于风险/账户报告。以不安全方式强制移除定义可能阻止 Native 应用迟到成交。

头寸收集会在元数据查找前跳过零余额和最终 WON/LOST 余额。缓存的到期信息无需查询；未知非最终持仓在每次收集中按市场执行一次 market-window 查找。缺失工具本身不表示到期。过期持仓无需重建历史工具。活跃未知持仓仍会导致报告失败。`provides_bulk_position_coverage=false` 表示省略的头寸并非空仓断言：不会合成平仓、现金入账或 payout。

公共 CustomSnapshot、native depth 和 BBO 共享场所 order book 订阅。DataClient 负责发现、rollover 和订阅切换；最终退役遵循 Native 保留机制。当前 batch 请求保留 `instrument_ids`；单成员边界使用 `single_instrument_id()`。不维护旧 API 兼容分支。

## 可选延迟遥测

遥测是选择启用、有界且可丢弃的。生产者绝不等待收集；饱和时丢弃测量并报告丢失。host 在回调外进行排空。分别测量命令、场所反馈和实际策略区间，并记录 API 计数和元数据命中。CPU microbenchmark、启动压力、loopback 回调和实时网络延迟是不同工作负载；重叠百分位数不能相加。线性冷历史验证和物理清除仍是实现限制，并非声称为常量时间 HFT 路径。

SubmissionAccountLockWait 和 SubmissionRegistration 直接测量本地注册边界；Preparation 在该边界之前结束。Registration 跨越嵌套锁和共享索引更新，而 CreateRequest 在之后开始。不可变哈希格式化和 worker 快照构建属于获取账户锁之前的 Preparation。有界 probe 仅在释放所有注册锁后发布这些样本。禁用的 probe 不读取额外时钟。这些经过时间区间包含调度影响；不要通过相减其独立百分位数来推断锁成本。测试指南记录了显式 loopback exporter。
