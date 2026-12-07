# 纯 Rust 交易应用平台：架构方案（审查稿）

> 状态：方案建议，供审查；未实施代码变更。  
> 日期：2026-12-07  
> 范围：承接本目录 `overview.md` 的数据客户端组装分析，扩展到执行客户端、Nautilus Trader 引擎、策略运行、回测报告和实盘交易平台。

## 1. 执行摘要

可以按数据客户端的模式设计执行客户端：由配置解析和运行编排层创建 venue-specific `ExecutionClientFactory` 与配置，注册至 Nautilus `LiveNode`；ExecutionEngine、RiskEngine、Cache、Portfolio 和 Trader 协同处理订单、风控、成交与策略回调。Nautilus 已提供这种 Rust 组合模型，AX adapter 的 `node_exec_tester.rs` 就同时注册 data/exec client、启用 reconciliation 并装入策略。

建议产品定位为**纯 Rust 应用平台，优先复用 Nautilus Trader Rust 核心与 adapters**，而不是重写交易引擎。平台负责配置/凭证/权限、策略运行管理、服务化 API、数据资产、回测任务、报告、审计与运维；Nautilus 负责交易运行时语义和交易引擎。服务边界按用户要求划分为两类：独立的**回测服务**，以及统一的**交易运行服务**。交易运行服务通过环境配置在模拟盘（paper/simulated）与正式盘（live）之间选择，二者沿用同一策略 crate、运行编排和 Nautilus node 组装模式，差异通过执行环境、execution client、凭证与安全门禁表达。回测与交易运行隔离进程/服务和资源池，避免回测负载影响交易运行；不把每个 engine 内部组件拆成 RPC 微服务。

“纯 Rust”在此方案中指平台自身的服务、worker、API 和基础设施 glue 均采用 Rust；数据格式/数据库/消息系统可使用相应存储服务。是否允许依赖 Nautilus 的外部 Rust crates/版本，仍需由项目决策确认。

## 2. 研究依据与现状

本方案是面向目标平台的**重新设计与独立实现**，不是复用、迁移或依赖 mqtrader-p 的运行时/代码。mqtrader-p 作为已经运行验证的参考项目，用于借鉴 Nautilus Rust API 的实践、策略封装与配置经验，并为成功链路和已知缺口提供依据；新平台采用自己的 crate 边界、配置模型、服务与 worker 实现。

### 2.1 现有数据客户端方案可复用的模式

本项目 `overview.md` 描述的构建模式分为：配置解析与 `CapturePlan`、runner 按 venue 构建 factory/config 并注册、Actor 管订阅生命周期、runtime/writer 处理后续数据。对交易应用平台而言，可保留“声明式配置 -> 强类型有效配置 -> 编译期 venue feature 检查 -> client factory/config 装配 -> node 生命周期”的模式，但把 capture 专属 Actor/writer 替换为交易策略/应用生命周期协调器，并补足凭证隔离、交易权限、安全启动检查及订单审计。

数据 client 不应自建 exchange protocol；执行 client 亦然。各 venue adapter 负责 API、WebSocket/REST、序列化和 venue 订单语义；平台 runner 只组装、提供安全配置、启动和观察。

### 2.2 Nautilus Trader 的可复用能力

mqtrader-p 已验证 Rust 侧构建 Nautilus `LiveNode`、注册 OKX data/execution clients、装载静态策略并运行 OKX 模拟盘；其配置选择、可观测性和回测报告等仍有平台化缺口。该经验是设计参考，不意味着新平台复用其 runtime 或代码。根据 `nautilus_trader/docs/concepts/architecture.md`，Nautilus 单个 kernel/node 内采用 DDD、事件驱动、消息总线和 ports/adapters：DataEngine 管数据路由，ExecutionEngine 管订单生命周期，RiskEngine 做提交前检查，Cache 保存交易状态，Portfolio 维护账户/仓位/PnL，Trader 管策略/Actor 生命周期。数据客户端向 DataEngine 提供行情；执行客户端向交易所发命令并将确认、成交等事件回送 ExecutionEngine。

Nautilus 支持 Backtest、Sandbox、Live 等环境上下文，共用核心 kernel 并由不同环境实现客户端/时钟/模拟行为。回测有 `BacktestEngine` 低阶 API 与基于 catalog/chunk 的 `BacktestNode` 配置式 API。实盘示例可在同一 `LiveNode` 中 `.add_data_client(...)`、`.add_exec_client(...)`、打开 reconciliation，并加入策略。

需注意：Nautilus 是交易运行时，不是完整多租户交易 SaaS。账户隔离、租户授权、密钥管理、API、调度、报告仓库、部署与运营控制面由平台补齐。Nautilus kernel 内各组件通过进程内消息/共享 cache 协作，不应未经设计就横向拆成独立服务。

## 3. 目标、边界与非目标

### 目标

- 统一构建和管理 data/execution clients、策略、回测与交易运行；回测和交易运行使用同一策略 crate与接口
- Rust 实现控制面和运行 worker，明确复用 Nautilus Rust API 的边界。
- 回测服务与交易运行服务独立部署、隔离资源；交易运行服务内部支持模拟盘/正式盘环境切换，并隔离各环境凭证和权限。
- 提供可追踪 run 状态、参数/数据/代码版本、订单/成交审计、回测报告与导出。
- 首版实现与验收不使用 Python。平台控制面、worker、策略、回测、报告与构建/运行流程只采用 Nautilus Rust crates 和 Rust APIs；不得依赖 Python bindings、Python controller、Python 策略包或隐式 Python sidecar。

### MVP 范围

- Venue/产品：Binance BTC USDⓈ-M 合约账户。具体 adapter InstrumentId、账户/持仓模式和订单规则须按当前 Nautilus 依赖核验。
- 部署：Linux 用于生产长驻 worker；macOS 用于本地开发、构建和单机验证，不要求 macOS 生产长驻部署。
- 验收策略：在新平台自己的公共策略 crate 中实现/接入 `ExecTester` 等效 smoke-test 策略，只用于验证 wiring，不纳入业务策略验收。mqtrader-p 的 ExecTester 可作为行为参考，但不是新平台的 crate 依赖或代码复用来源。
- 首版工作重点：动态配置驱动的 data/execution client 构建、运行期间行情/订单/账户状态观测，以及独立 Backtest Service 的结果汇总与报告。

### 非目标（第一阶段）

- 重写交易所协议或 Nautilus 核心引擎。
- 初期支持所有 adapter、所有订单类型、跨交易所智能路由、用户自定义任意插件。
- 宣称微服务天然提供高可用或 exactly-once；交易和事件处理需按幂等与可恢复语义设计。
- 让外部控制面承担实时行情/下单的逐事件转发。数据面和交易面应留在本地 worker/kernel。

## 4. 可行度与能力边界

整体可行度：**高，但主要工程难点在平台编排、事件持久化和报告产品化，而非重写撮合/交易语义。**当前依赖源码中的 `BacktestNode::run()` 返回 `Vec<BacktestResult>`，结果包含 run 时间范围、耗时、事件/订单/持仓计数、PNL/returns/general stats 与 returns series；因此可直接获取回测摘要并生成版本化 JSON/CSV/HTML 报告。详细逐笔报告可由 Nautilus result canonical projection 或 engine/cache 的订单、成交、position/account snapshots 补充提取，须在目标 revision 验证所需 Rust API 和数据完整性。

运行观测亦可行，但分为两类，不应误以为 `LiveNodeHandle` 单独就是完整交易 dashboard：其 Rust API 暴露 node state、stop 控制和 runner metrics snapshot；策略/订单/成交/账户与组合状态，需要在 worker 内通过 Nautilus 支持的 Trader、Cache、MessageBus/event stream 或 streaming 接口读取，并由平台 adapter 转成稳定版本化 DTO，异步写入 audit/event store 与 metrics backend。需避免在行情热路径同步写远端 DB、把控制面做成逐事件代理，或跨线程传递 Nautilus 非 Send 的 kernel 对象。先按当前依赖 revision 验证各 Rust API/feature 可用，再确定最窄集成点；如果某类细粒度观测没有公开 Rust API，使用 Nautilus streaming/public event extension 或在策略/worker 边界补充，而不是 fork 重写 engine。

动态配置同样可行：RunSpec 静态描述启用的 venue、market/product、market-data 与 execution profile、instrument/subscriptions、credentials 引用和策略版本；运行进程启动时通过编译期 registry 解析 adapter factory/config 并装配 Nautilus node。它是**配置驱动的启动时构建**，不代表运行中替换 client。Paper/live 和 client 变更均停止当前 run，再用新 generation 的 immutable spec 启动 worker。首版只实现 Binance BTC USDⓈ-M；策略 wiring 测试用新平台自有 smoke-test 策略。

因此 MVP 的主要交付是：RunSpec→data/execution client factories→LiveNode/BacktestNode 的可重复装配；可查询的运行事件/状态/PnL/order/fill observation；以及从 Nautilus BacktestResult + 交易/账户记录生成并可复现的 backtest report。

## 5. 架构选择

| 方案 | 优点 | 代价/风险 | 判断 |
|---|---|---|---|
| A. 基于 Nautilus Rust 内核独立实现平台控制面 + 隔离运行 worker | 最大复用 Nautilus 内核/adapter/backtest；边界清晰 | 受 Nautilus API/版本/许可和数据类型约束；Rust 接口成熟度要验证 | **已选定** |
| B. 从零实现纯 Rust 引擎，借鉴 Nautilus 架构 | 完全掌控领域模型、存储与演进 | 需要重做事件排序、订单状态机、风险、模拟撮合、账本、reconciliation、适配器；复杂度/风险很高 | 不建议，除非明确不可复用依赖 |
| C. 每个组件微服务化，engine/data/risk/order 分布式通信 | 可独立扩缩容和跨团队部署 | 延迟、故障语义、状态一致性、版本兼容和运维复杂；破坏内存内同步交易语义 | 不建议作为首版 |

已确定采用**方案 A：模块化 Rust 控制面 + 两类独立运行服务 + worker 内模块化单体交易内核**：Backtest Service 与 Trading Runtime Service 分开部署；Trading Runtime Service 使用同一套运行编排，根据 `environment = paper | live` 选择模拟执行 client 或真实 venue execution client。两种环境仍须使用不同配置、凭证、权限、网络策略和启动门禁，不能通过运行时热切换正在运行的 node。策略 crate、策略接口和 node 组装流程共用。API、调度、元数据、报告服务可独立扩展。

## 5. 逻辑架构与服务边界

```mermaid
flowchart LR
  UI[CLI / UI / API clients] --> API[Platform API]
  API --> DB[(Metadata DB)]
  API --> Q[Job / Control Queue]
  API --> SEC[Secrets Manager]
  Q --> SCH[Scheduler / Run Controller]
  SCH --> BW[Backtest Service / Worker Pool]
  SCH --> TRS[Trading Runtime Service]
  TRS -->|start/stop/status, environment=paper/live| W[Trading Worker per run or risk domain]
  BW -->|同一策略 crate| STRAT[platform-strategies]
  W -->|同一策略 crate| STRAT
  BW --> CAT[(Parquet Catalog / Object Storage)]
  BW --> REP[Report Builder]
  REP --> OBJ[(Report Artifacts)]
  W --> N[Shared Nautilus Node Assembly]
  N --> SIM[Paper profile: simulated execution client]
  N --> LIVE[Live profile: venue execution client]
  N --> MD[Data clients]
  SIM -->|simulated order events| N
  LIVE -->|orders and execution events| VENUE[Venue APIs]
  MD -->|market data| VENUE
  W --> AUD[(Append-only run / order audit)]
  W --> MET[Metrics / Logs / Traces]
```

### 5.1 Platform API / Control Plane

Rust HTTP/gRPC API，负责 workspace/project、策略包/版本、数据集、venue/account 配置引用、回测/实盘 run 的 CRUD、授权与审计。只接收秘密引用 ID，不在普通配置/数据库/日志中存明文 credential。实盘提交需有权限策略、环境标记、账户映射和明确的 armed/approval 状态。

### 5.2 配置与运行编排

将 API 请求解析为不可变、版本化的 `RunSpec`，做字段、feature、instrument、data coverage、账户权限和 client route 校验。生成 `ResolvedRunSpec` 并记录散列、策略 artifact hash、Nautilus revision、配置 schema version、数据集 snapshot/version、时钟/撮合/费用模型。执行 worker 在本地根据 spec 装配 node，而非控制面远程逐项操作 engine。

抽象边界可先采用 Rust 静态枚举和 feature-gated builders：`VenueDataClientBuilder`、`VenueExecutionClientBuilder`、`NodeFactory`。Nautilus factory traits 本身是编译期接口，首版不引入动态加载插件。避免一个巨型 runner：每 venue builder 管 factory/config，environment node assembler 管 client 注册、cache、风险、strategy 和生命周期。

### 5.3 Data Plane 与 Storage

行情/订单事件、策略回调、风控与撮合在同一 worker 的 Nautilus node 内运行。历史数据通过 Nautilus-compatible Parquet catalog/object storage 供回测读取；实时交易状态和审计另有持久化策略，不能把 Parquet 分析 catalog 当作订单事务账本。对目录写入、事件落盘和数据库异步写入分别定义 durability/SLO。

### 5.4 Backtest Service

控制面创建回测任务，scheduler 按数据位置、CPU/内存、队列与优先级选择隔离的 Backtest Worker。Worker 与 Trading Runtime Service 使用同一个 `platform-strategies` crate 和策略注册/参数接口，只替换为 Nautilus backtest node/engine、历史数据 reader 和 simulated venue/fill models。采用固定 clock、确定性排序和显式 fee/slippage/fill/liquidity/accounting 参数。任务状态、进度和取消通过控制通道更新，数据与结果不经 API 热路径搬运。完成后产生结构化 run summary + 详细交易/订单/指标 + 报告文件，报告服务生成 HTML/JSON/CSV 等版本化 artifact，报告引用输入 spec 和数据快照以便复现。

回测与交易运行的差别属于环境与运行服务边界，不应产生策略源码分叉：共享策略逻辑和参数 schema，环境特有能力通过显式运行上下文/能力接口表达；避免策略隐式判断当前环境而绕过风险或假设真实成交。

### 5.5 Trading Runtime Service（模拟盘与正式盘共用）

这是单一服务类型，按每个 run 的不可变环境 profile 选择 paper 或 live。首版 MVP 固定 Binance BTC 合约账户；具体 USDⓈ-M/COIN-M、账户类型/持仓模式和 instrument definition 作为实施前必须锁定的 venue 配置。首版 Paper 选 Nautilus `SandboxExecutionClient`：data client 连接真实实时行情，订单交给本地模拟撮合，不向 Binance 发送订单；不同时支持 Binance testnet paper execution，除非后续发现 SandboxExecutionClient 无法满足 MVP 验收。

`SandboxExecutionClient` 是由 `LiveNode` 管理的同步模拟 execution client，不是 Binance testnet/paper-account API。首版选此模式：paper profile 使用实时 Binance BTC 合约行情和 SandboxExecutionClient 的本地模拟撮合，不向 Binance 发送订单；不接 Binance testnet/sandbox 下单 API，也不自建撮合引擎。运行实际使用 Nautilus `Environment::Live` 的 LiveNode（data client 需要 live 连接），因此产品层 RunSpec 要分别记录 `trading_profile=paper|live` 与 `nautilus_environment=Live`，不能混为同一个枚举。Paper 策略经历 LiveNode 的连接、订阅、行情 callback 和同一策略逻辑，订单/成交由 Nautilus Sandbox matching engine 产生；撮合、排队、延迟及订单行为不等于实盘，需在 RunSpec 和报告中注明。正式盘使用相同 node 组装和策略 crate，切换到 Binance execution adapter、真实 credentials、权限和 reconciliation。

运行控制命令为 start/pause/stop/flatten（按环境与权限配置）、状态查询。控制面不可达时，worker 根据预置策略继续安全运行或进入降级/停止；不能依赖 API 长连接保持订单状态。停止先阻止新策略指令，再按策略执行 cancel/flatten policy（paper 与 live 可配置不同策略），等待 reconciliation/事件落盘与 node shutdown，超时则明确报告未完成而非伪报成功。

### 5.6 Nautilus Kernel 的使用与控制面边界（源码分析）

本方案不把 `NautilusKernel` 当成远程服务或平台级共享对象。源码中它是一个 node 生命周期内的进程内核心：拥有共享 clock、cache、portfolio、data/risk/execution engines、order emulator、Trader 与内部 MessageBus。内核及核心对象大量使用 `Rc<RefCell<_>>`，其文档明确说明 kernel 不是跨线程同步边界；MessageBus endpoints 也依赖线程本地状态。因此，控制面不持有 kernel 引用、不跨线程传递 kernel 类型，也不从外部逐事件调用 kernel 内部 engines。

推荐使用 **control plane -> worker supervisor -> 单个 Nautilus runtime per worker process**：

- **控制面**管理持久化 `RunSpec`、权限、环境 profile、运行状态投影和控制命令，不链接到进程内 kernel 对象。
- **Worker supervisor** 是平台的 Rust 入口，校验 run generation 和配置，解析 secrets 引用，构造 Nautilus node，把 node 的生命周期映射到 worker protocol，并持续上报心跳、状态、指标和故障。
- **Nautilus node/kernel** 在 worker 进程内独占线程与运行时，直接运行策略、数据/执行 client、风控、Portfolio 和 MessageBus。订单和行情不经控制面代理。
- **`platform-strategies`** 是唯一策略源码 crate，静态注册具体 Nautilus Strategy 实现。Backtest Worker 和 Trading Worker 对同一策略 key/version 进行注册和实例化，传入同一份版本化参数；策略逻辑不得按环境复制。

当前源码有明确的重要约束：`LiveNode::acquire_process` 阻止同一进程同时构建第二个 LiveNode，且 LiveNode 文档说明 disposed/drop 后也需释放旧 node 才能构造新实例，因为 thread-local messaging 可能仍被旧 node 访问。故首版采用“一份 Trading Worker 进程对应一个 LiveNode/run 或一个明确风险隔离域”的模型；禁止把不同客户或 live/paper node 并置于同一进程。更换环境采用 stop、dispose/drop、再由新 worker 进程启动新 RunSpec，不热切换执行 client/凭证。BacktestEngine 使用相同 NautilusKernel，但也为独立 engine 实例持有 kernel；并发/复用策略需按源码线程局部 runner、logging ownership 与 process 限制单独验证，首版以独立 backtest worker process/job 为安全边界。

#### 5.6.1 复用 Nautilus 节点 API，而非自己拼装 kernel 内部部件

源码架构文档把 Backtest、Sandbox、Live 描述为共享 `NautilusKernel` 核心；差异由环境配置、client adapters、clock 和 node orchestration 承担。平台只需为目标 run 选择 Nautilus 已提供的 node/engine API：

- **Live/paper**：通过 `LiveNode::builder(trader_id, Environment::Live)` 构造实时运行 node；paper 首版使用 Nautilus `nautilus-sandbox` 的 `SandboxExecutionClientFactory` / `SandboxExecutionClientConfig` 作为 simulated execution client，并接入 Binance BTC 合约实时 market-data client。`LiveNodeBuilder::add_simulated_exec_client(...)` 是源码提供的注册路径。正式盘使用相同 `LiveNode` 组装与策略，改为注册 Binance execution factory 并配置凭证/reconciliation。`trading_profile` 在产品层区分 paper/live；二者不可共用一个正在运行的 node。
- **Backtest**：目录数据驱动的批量/流式任务优先使用 `BacktestNode` 和 `BacktestRunConfig`，利用其 catalog factory、instrument 查询、chunked replay 与结果汇总；需要自定义数据注入、venue/strategy 组合或精细控制时使用 `BacktestEngine` 的 `add_venue`、`add_instrument`、`add_strategy`、`add_data`、`run` 与 result API。Rust 示例 `crates/backtest/examples/engine_ema_cross.rs` 展示了原生策略经 BacktestEngine 运行。
- 不在平台 crate 重新实现 DataEngine、ExecutionEngine、RiskEngine、Portfolio、Cache、模拟撮合和 reconciliation。平台只封装 Nautilus 公共 builder/factory/config 接口，薄适配层负责 RunSpec 到 Nautilus 配置的映射。
- 在锁定 revision 下优先 Rust public APIs。`LiveNodeConfig.controller` 的 importable controller 当前在无 `python` feature 下会报错，故纯 Rust 首版使用 Rust 原生静态策略注册与 `LiveNode::add_strategy`，不依赖 Python controller/import path。源码中 LiveNode 插件 hosting 也明确需要 host-side support，不能把 guest SDK 当成已有的 Rust 动态加载宿主。

#### 5.6.2 Worker 生命周期状态机与操作流程

平台状态是 worker/node 状态的耐久投影，不冒充 Nautilus 本身内部所有状态：

```text
QUEUED -> ALLOCATING -> CONFIGURING -> STARTING -> READY -> RUNNING
                                                   |          |
                                                   +-> FAILED +-> DEGRADED
RUNNING / DEGRADED -> STOP_REQUESTED -> DRAINING -> STOPPED
                                          +-------> FAILED_STOP
```

Paper/live Trading Worker 创建流程：

1. Worker 领取有 generation/fencing token 的 start command，校验 command 幂等键、`RunSpec` hash、engine/adapter build 与策略版本。
2. 按固定 profile 组装 `LiveNode`。Paper 使用 `Environment::Live`、Binance BTC 实时 data client + `nautilus-sandbox::SandboxExecutionClientFactory`（经 `add_simulated_exec_client`）和明确的模拟账户/撮合参数，不注入 live execution secret；Live 注册 Binance data/execution factories，注入短期凭证并启用 reconciliation。RunSpec 同时记录产品 `trading_profile` 和 Nautilus `environment`。
3. 在 worker 的专属执行上下文构造并 build `LiveNode`，注册 data/execution clients、路由、reconciliation、缓存/事件存储 backing；策略应在 node Idle、run loop 启动之前，使用 `add_strategy()` 完成注册。执行 client 与策略注册等 node mutation 不在运行中并发修改。
4. 平台 Worker 使用 `LiveNode::run_with_mode(NodeRunMode::Hosted)`；Hosted 模式由 host 应用负责 OS signal 与进程生命周期，Nautilus 仍运行自己的 async runner/event loop。worker 的控制通道只接收高层 pause/stop/status 等命令。stop 可通过线程安全 `LiveNodeHandle` 发出；其他 node mutation 交由 node 所属执行上下文按公开 API 顺序操作。不得另开线程直接 borrow kernel 内部 `Rc<RefCell<_>>`。
5. `LiveNodeHandle` 是源码提供的线程安全控制面，提供 stop request、node state、metrics snapshot；它不是完整 admin API，也不覆盖全部平台状态。worker 可用它发停止/读状态，并结合启动阶段和 `LiveNode::run_with_mode` 完成/错误结果推导 readiness 与最终状态。其他控制操作应通过受支持的 Nautilus typed commands/controller 或平台在 worker 侧编排，不能直接远程调用内部 engine。
6. Readiness 按阶段上报：node constructed、data clients connected、instrument definitions/cache ready、execution clients connected、startup reconciliation complete（live）、strategy started、first market data observed。只有门禁满足后平台才标 READY/RUNNING；通用 NodeState 的 Starting/Running 不等价于所有业务 readiness 条件。
7. stop 命令先持久化接受状态与 generation，发送 node handle stop 请求；Hosted run loop 执行 trader stop、处理 residual events/grace period、finalize、disconnect 和 drain。worker 将 flush/reconciliation/stop error、exit code 和最终 metrics 记录后才 ACK 完成。flatten/cancel orders 是独立、有权限和明确策略的操作，不能等同于简单停止。

#### 5.6.3 回测 worker 使用模式

每个回测 job（或受控 batch）在独立 worker 进程中创建新的 `BacktestNode`/`BacktestEngine`，避免共享全局日志、thread-local message bus、runner command queue 和非 `Send` kernel 状态。BacktestNode 源码表明它可持有多个 run config/engine；是否在同一个 worker 中多 run 并行，不应仅从这个容器结构推导为线程安全，应保持顺序执行或每个并发槽位隔离进程，直至验证完成。

回测流程：准备 catalog/data snapshot 与配置 -> 构造 `BacktestRunConfig`/engine config 和模拟 venue -> `BacktestNode::build()` 创建 engines -> 通过 `get_engine_mut(run_id)` 取得对应 `BacktestEngine` 并调用 `add_strategy`，或者直接构造 `BacktestEngine` 后注册 venue/instrument/strategy -> catalog load/replay（或 engine add data/run）-> 收集 Nautilus `BacktestResult`/统计与 orders/fills/positions -> 写平台 run summary 和报告 artifacts -> dispose engine/node -> 以最终状态完成 job。`BacktestRunConfig` 描述 engine、venue 和 data，并不直接承载任意 Rust Strategy 实例；策略实例需由 worker 在 Rust 侧装入 engine。一次性任务结束后不尝试在同一 BacktestNode 上无限复用已 dispose engine；按 Nautilus 生命周期新建实例。

#### 5.6.4 Kernel 状态、持久化与控制命令

明确区分三类状态，避免把 Nautilus cache 误当作平台数据库：

1. **控制面状态**：RunSpec、环境、worker lease/generation、desired/observed lifecycle、审批、报告 URI、command idempotency，放平台 metadata store。
2. **Nautilus runtime/cache 状态**：instrument/account/order/position 等运行中低延迟状态；可按 Nautilus cache database backing 和 state load/save 配置持久化，但恢复仍以 live venue reconciliation 和 Nautilus 支持的状态流程为准。
3. **事件/审计与分析数据**：Nautilus event store 用于其支持的 run audit/replay 语义；Streaming/catalog 用于行情/事件分析和回测输入；平台订单审计为可审计、可查询的持久化 projection。MessageBus backing 是实时消息 transport，不是 durable state recovery 的替代品。三类存储的权威性、保留期、恢复用途和 schema version 分开定义。

命令协议建议 `StartRun`、`PauseStrategy`、`ResumeStrategy`、`StopRun`、`CancelOpenOrders`、`FlattenPositions`、`GetStatus`。命令使用 run_id + generation + idempotency_key + deadline；worker 收到重复命令返回已有结果，过期 generation 拒绝控制。启动和停机命令必须跨控制 DB/outbox 与 worker ack 设计恢复，不宣称 exactly-once。Nautilus LiveNodeHandle 的 stop 是 node-level stop signal；pause/resume strategy、cancel/flatten 的实现需确认 Nautilus typed command/Trader API 和策略能力，定义清楚不可用时的行为。

#### 5.6.5 应用侧 Rust facade

平台可提供窄的 worker 内 Rust facade，隔离 Nautilus 适配层与 RunSpec 映射，但首版无需抽象出可跨线程传送的通用 kernel trait。Nautilus node/engine 由所属 worker 的单一执行上下文创建、调用、销毁；控制面与 supervisor 之间仅交换 owned、序列化 DTO 与 channels。由于 kernel 含非 `Send` 状态，任何要求 `Send + Sync` 的 facade、actor 或 executor 接法，都须在固定 Nautilus revision 下实测。最简单可靠的首版是 Backtest Worker/Trading Worker 两个 Rust binary 直接调用 Nautilus public APIs，共享配置映射与策略 crate。

#### 5.6.6 源码依据和验证清单

本节依据 sibling checkout `/Volumes/wdata/trader/nautilus_trader` 当前源码（编写时本地 revision；发布应 pin 到明确 SHA）：

- `crates/system/src/kernel.rs`：`NautilusKernel` 字段/所有权、生命周期文档、start/start_async/start_trader/stop_trader/reset/dispose、cache/event store 注入。
- `crates/system/src/builder.rs`：Kernel builder 的环境、clock、cache、engine、portfolio、message bus、event-store 配置。
- `crates/live/src/node/mod.rs`、`node/builder.rs`、`node/state.rs`：LiveNode 持有 kernel、process ownership 限制、builder factories、node startup/reconciliation、run_with_mode、graceful stop、handle stop/state/metrics。
- `crates/backtest/src/engine.rs`、`node.rs` 与 `crates/backtest/examples/engine_ema_cross.rs`：回测 engine/node、catalog-driven run 和原生 Rust strategy 组合。
- `docs/concepts/architecture.md`、`docs/concepts/backtesting/apis-and-runs.md`：上游文档描述的共用 kernel 架构和 BacktestNode/BacktestEngine API 适用范围。

进入实现阶段前以固定 Nautilus SHA 建最小 spike，验证 Rust-only `LiveNodeBuilder -> add_data_client/add_exec_client/add_simulated_exec_client -> add_strategy -> run_with_mode(Hosted)`、同策略接 `BacktestEngine/BacktestNode`、进程退出和重启、node stop/drain、模拟/实盘隔离、cache backing/event-store/reconciliation 语义、signal 由 host 负责，以及实际 Cargo features/license。若源码 API 和本方案的抽象名/能力不一致，以锁定 revision 的 Rust API 实际行为为准，补充兼容层或调整 facade。


## 6. 执行客户端组装与订单生命周期

执行客户端的 config 通常涉及 environment、account/client id、API credentials、账户模式、provider/instrument metadata、连接及重试参数。与数据端一样，在 config resolve 时检查凭证引用、feature 编译支持、venue 产品类型、instrument 路由唯一性和 data/exec venue 一致性；不输出秘密。

建议交易运行服务装配流程（paper/live 共用编排；凭证、执行 client 与安全门禁按环境分支）：

1. 加载不可变 `RunSpec`，核对 worker image/engine/adapter 版本及策略哈希。
2. 从 secrets provider 解引用凭证并建立短生命周期凭证上下文。
3. 按 profile 组装 `LiveNode` 和 execution engine config。Paper 注册真实 data client + `nautilus-sandbox::SandboxExecutionClientFactory`（经 `add_simulated_exec_client`）及模拟账户/撮合参数；live 注册真实 data client + venue execution factory，注入短期凭证并启用 reconciliation。
4. 加载 instruments、account state；两种环境等待连接和数据 readiness，live 还需等待账户与订单状态 reconciliation 达成。
5. 从公共 `platform-strategies` crate 注册并启动所选策略。订单路径统一为 Strategy -> RiskEngine -> ExecutionEngine -> ExecutionClient -> simulated venue/live venue；回报返回 ExecutionEngine/Cache/MessageBus/Portfolio/strategy。
6. 将订单命令、client request ID、venue order ID、状态变更、成交与错误写入带关联 ID 的审计流；对重试区分明确拒绝、明确未发送、结果未知，绝不盲目重复非幂等下单。

风险检查至少包括最大订单数量/名义金额、单品种与组合暴露、下单频率、每日亏损、允许品种/方向、reduce-only 约束、价格偏离、账户余额、kill switch。Nautilus RiskEngine 能提供核心校验，但产品级额度、用户授权和独立硬熔断策略应由平台配置与 worker watchdog 共同负责，并避免双重配置语义不一致。

## 7. 回测与实盘报告/审计模型

统一 `Run` 概念，但区分 `BacktestRun` / `LiveRun`，共享元数据字段并保持环境特有字段：

- identity：run_id、owner/project、策略 artifact/version/hash、创建者、标签。
- reproducibility：RunSpec hash、engine/adapter git revision、Rust build/image digest、数据集/目录 snapshot、时间范围、时区、时钟/排序、instrument definitions。
- simulation：venue/account config、初始资金、币种、费用/返佣、滑点、延迟、撮合/深度模型、margin/accounting 模型、随机种子。
- outcome：状态、开始/结束、停止原因、错误分类、指标版本、报告 artifact URI。
- live audit：凭证引用（非凭证本身）、审批记录、连接/重连、风险拒绝、订单请求与状态、成交、人工控制动作、reconciliation 差异。

回测报告指标应明确计算口径和版本：收益/回撤、风险调整收益、胜率、盈亏比、持仓/换手、费用和滑点、基准比较、按日/品种切片、订单 fill/slippage 质量。展示输入数据缺口、无效数据和模拟假设；报告不是收益承诺。实盘报告以真实 account/order/fill/position 事件计算，与回测指标注明不同口径，不能混为同一事实来源。

## 8. 可靠性、安全与可观测性

- **故障域与环境隔离**：回测 worker 无 venue trading secret 和 live egress；Trading Runtime Service 的 paper/live run 使用同一服务实现与策略 crate，但凭证、队列/namespace、网络策略和部署配置按 profile 隔离。Live Worker 不与回测共享 CPU 限额/队列。Secrets、数据库和 object storage 单独授权。
- **状态恢复**：平台 DB 管 run/control metadata，worker/Nautilus cache 与 venue 为运行态；启动时以 venue reconciliation 处理断线期间状态，不假设仅凭本地快照即可恢复真实订单。
- **幂等**：API start/stop 带 idempotency key；调度消息至少一次，worker 对 run generation fencing；订单提交对未知结果采取查询/对账优先。
- **生命周期**：STARTING -> READY -> RUNNING -> DEGRADED/STOPPING -> STOPPED/FAULTED，分别保留 client connected、instrument ready、reconciled、strategy running 等细粒度 readiness。
- **可观测性**：run/strategy/client/account/instrument 维度指标；连接阶段错误链、延迟、重连、订阅、行情年龄、订单确认/成交延迟、拒单、exposure、PnL、queue/write 健康；凭证、签名和敏感 header 全面脱敏。
- **代理与网络**：运行时 venue 出站代理必须由真实 adapter connector 支持并端到端验证，不能从 Cargo/Git 代理推断。每 venue 记录 endpoint 和 transport 状态但隐藏敏感 URL 信息。
- **安全上线**：先 sandbox/paper 环境；默认 dry-run 或无交易权限；real environment 需明确账户白名单、限额、二次批准/部署审批及紧急 kill switch。

## 9. Rust workspace 与模块建议

```text
crates/
  platform-domain/       # RunSpec、状态、策略/账户/数据集 ID，纯领域模型
  platform-config/       # schema、解析、校验、版本迁移
  platform-api/          # HTTP/gRPC、认证授权、控制面 API
  platform-control/      # scheduler、状态协调、幂等 command/outbox
  platform-secrets/      # secrets provider interface 与实现
  platform-storage/      # metadata DB、audit、artifact/catalog 接口
  platform-nautilus/     # Nautilus 版本封装、node/client builders
  platform-strategies/   # 所有策略的公共 Rust crate、注册表与共享参数/版本接口
  platform-backtest/     # BacktestNode/Engine worker；消费 platform-strategies
  platform-trading/      # 统一 paper/live Trading Runtime Service；消费 platform-strategies
  platform-report/       # 报告指标/格式和 artifact builder
  platform-worker/       # worker entrypoint；backtest/trading 可分 binary 或共用 binary 的不同角色
  platform-cli/          # validate/submit/status/stop/report 等
```

领域 crate 不应依赖 HTTP 或 Nautilus 具体类型；`platform-nautilus` 做版本适配，服务层使用平台 ID/DTO。`platform-strategies` 是平台统一策略源码与注册入口，由回测服务和交易运行服务共同依赖；策略应通过共享的策略接口接收运行参数，环境差异不得散落成各自复制的策略实现。只有运行时装配/执行 client、时钟和模拟/真实撮合语义因环境不同而分支。若 Rust API 无法覆盖所需组件或存在 Python-only 能力，须逐项盘点；不能只因项目目标写“纯 Rust”就假定 API 完整。可将确实缺失的能力列为阻塞项，不建议静默引入 Python 运行时。

## 10. 部署拓扑与演进路线

### 阶段 0：验证复用可行性

盘点 Nautilus 仓库当前 revision、license、Rust public API、crates 特性、BacktestNode/LiveNode 能力和 data/exec adapter 配对；用现有 capture catalog 做一个策略回测和 sandbox 执行垂直原型。验证 build reproducibility、connection/readiness、reconciliation、报告所需数据出口和停止语义。阶段 0 通过条件是无需 Python 即可用 Rust 创建并运行目标策略/回测/live node。

### 阶段 1：模块化单体与本地 worker

实现 config/RunSpec、公共 `platform-strategies` crate、单次 backtest worker、报告产物，以及统一 Trading Runtime Service 的单账户 paper/live 两种启动 profile、状态查询/停止、基础 risk guard/audit。先验证同一策略 crate 在回测、paper 和 live profile 中可构建并运行；API、调度可暂时同一个部署 binary，Backtest Worker 与 Trading Worker 独立进程。

### 阶段 2：隔离服务化

将 API/control DB、scheduler、Backtest Service/worker pool、Trading Runtime Service/worker pool、报告/artifact 独立部署。交易运行服务仍为一个产品服务类型，但 paper 与 live 可以由不同 worker instance/profile 承载，分别绑定队列/namespace、网络策略和秘密权限；这属于同一运行服务的环境隔离，不是拆成两个独立业务服务。live profile 按账户/风险域分配；支持 heartbeat、lease、fencing、有限重试、滚动升级策略。Backtest Worker 与 Trading Worker 不共享进程；paper profile 不授予 live 凭证或真实下单 egress。

### 阶段 3：多策略、多账户与规模化

在通过状态隔离、性能、recovery 和安全验证后，支持多账户节点、参数扫描、更多 venues、策略版本灰度、跨区域只读报告。策略隔离、资源限额、部署审批和账本核对需先于任意租户运行用户代码。

## 11. 主要风险与待验证问题

1. **Rust-only 验收约束**：平台控制面、worker、策略、回测、报告与构建/运行流程均不得依赖 Python；只使用当前 Nautilus revision 暴露的 Rust crates/APIs。该约束已确定。
2. **Rust API 完整性**：需针对锁定 revision 确认目标 strategies、catalog、报告统计、backtest config 和 adapters 都能通过 Rust API 使用，不把 Python binding 能力误当作 Rust API。
3. **Nautilus 许可与版本**：检查 Nautilus 当前许可证、上游变更、fork/sibling checkout 策略和发布义务；建立固定版本、SBOM、漏洞与升级流程。
1. **策略 MVP**：基于 mqtrader-p 的静态策略和 `demo-strategy`/`ExecTester` 做平台 smoke-test；策略框架贯通后再决定 GMMA-SR 是否为首个业务策略，并完成其指标/预热/订单与风险审查。
2. **策略 crate 契约**：锁定公共 crate 的 Rust `Strategy` 实现、静态注册 key、serde 参数 schema、策略版本和 Nautilus 版本兼容规则；回测/paper/live 使用同一实现。
3. **已确定的 paper 模式**：Nautilus SandboxExecutionClient + 实时 Binance BTC 行情、本地撮合；MVP 不使用 Binance testnet 下单，也不提供多个 paper engine。撮合模型的真实度限制写入报告。
6. **多账户/多租户边界**：共享 node/cache 的账户路由及策略隔离不是自然成立，首版应缩小范围。
7. **交易恢复语义**：venue 断线、ACK 丢失、部分成交与 cancel/replace race 必须在 sandbox/故障注入中测试。
8. **数据/审计真相源与指标**：catalog、metadata DB、实时 cache、venue state 的权威字段，以及手续费、funding、汇率、衍生品会计模型需定义清楚。
9. **执行权限**：自动交易会产生真实损失，生产部署、秘密读取、账户授权、最大风险额度和人工停机机制不可省略。

## 12. 已确认决策与剩余细节

以下为实现前的产品配置细节，不再重新讨论已经确定的架构/paper/Python/依赖版本选择：

1. **策略验收**：新平台自有 smoke-test 策略仅验证 wiring，不验收 GMMA-SR 或其他业务策略。
2. **策略契约细化**：为共享策略 crate 固定静态注册 key、参数 serde schema/version、factory API 和 Nautilus 兼容版本字段。
3. **Binance BTC 合约配置**：已确定 USDⓈ-M；后续从当前 Nautilus Binance adapter/provider definitions 核验实际 symbol/InstrumentId、账户/持仓模式、初始保证金币种和订单精度/限额。
4. **部署验收边界**：已确定 Linux 为生产长驻 worker 部署目标；macOS 用于本地开发、构建和单机验证，不要求承担生产长驻部署。

架构已确定为方案 A；paper 首版固定使用实时 Binance 行情 + Nautilus SandboxExecutionClient；不使用 Python；实现核验沿用当前 catalog_capture Nautilus 依赖/CI revision。具体 instrument ID 必须从当前依赖版本 adapter/provider 的实际 definitions 核验后记录，不能按经验推测。
