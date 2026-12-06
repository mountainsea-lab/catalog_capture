# Nautilus 数据客户端的构建与封装：现状分析及流程设计

> 状态：供审查的分析稿。本文描述当前仓库实现，并提出流程整理建议，不代表已批准或实施新的代码改动。
>
> 分析范围：CLI 从 TOML 配置出发，选择 Nautilus venue data client factory/config，构建 LiveNode，订阅行情，并将事件交由本项目 Capture Actor 和 catalog writer 持久化。重点讨论数据客户端的组装边界、数据/控制流程和当前连接诊断限制。

## 1. 结论摘要

当前项目没有重新实现 Binance、Deribit 等交易所 WebSocket 协议，也没有自己实现 Nautilus 的 `DataClient` trait。每个 venue 的传输、协议解析、instrument provider 和 Nautilus 消息发布由 sibling checkout `nautilus_trader_quantity_commission` 中对应的 adapter 提供。

本项目的封装位于更高一层：

1. CLI 配置模块将 TOML 字符串转成强类型 venue 配置与 `CapturePlan`。
2. `catalog-capture-cli/src/runner.rs` 根据 venue 类型、编译 feature、凭证和 plan 创建 Nautilus 的 `DataClientFactory` 与 `DataClientConfig`，逐个注册到 `LiveNode` builder。
3. `catalog-capture-runtime-adapter` 提供本项目的 `CatalogCaptureActor`，通过 Nautilus Actor/DataActor 的 subscribe API 请求市场数据。
4. Nautilus DataEngine 负责连接 client、维护 instrument/cache 和路由订阅；收到的行情由 Actor 回调接收，转入本项目的后台 writer/runtime，落入 Nautilus-compatible Parquet catalog。

因此，当前分层是“venue adapter 管连接协议；CLI runner 管创建与注入；Capture Actor 管订阅生命周期与消费；capture core/runtime 管排队、写入、flush、质量记录”。

## 2. 组件边界与职责

| 层 | 关键实现 | 当前职责 | 不负责什么 |
|---|---|---|---|
| CLI 入口 | `crates/catalog-capture-cli/src/main.rs` | 解析 `run`、`validate` 等命令；dotenv 初始化；加载并校验配置；调度 runner | 不实现交易所网络协议 |
| TOML 配置/解析 | `crates/catalog-capture-cli/src/config/` | 读 TOML，解析 `[[venues]]`、instrument/data selectors、output/runtime，生成 `EffectiveConfig` 和 `CapturePlan` | 不直接连 venue |
| Capture Plan | `crates/catalog-capture-core/src/plan.rs` | 表达 instrument、quote、trade、bar、book 等订阅和自定义数据工作 | 不创建 Nautilus client |
| Venue client 组装 | `crates/catalog-capture-cli/src/runner.rs` | 按 `VenueRuntimeConfig` 建立 adapter factory/config，配置 instrument provider、environment、credentials、client ID 等，注入 LiveNode builder | 不实现底层 WebSocket、REST 协议解析 |
| Nautilus venue adapters | sibling `../nautilus_trader_quantity_commission/crates/adapters/*` | 提供 `*DataClientFactory`、`*DataClientConfig` 及协议/连接实现 | 不负责本项目的 catalog capture 策略 |
| Capture Actor | `crates/catalog-capture-runtime-adapter/src/actor/` | 启动时 bootstrap instrument、依据 CapturePlan 订阅；处理 DataActor callbacks；动态 universe 更新；关闭和等待 writer | 不构造每个 venue 的 factory |
| Writer/runtime | `crates/catalog-capture-core` 与 runtime adapter actor runtime | 对不同数据 family 排队、写 catalog、flush/seal、统计 drop/error/worker 状态 | 不拥有 venue 网络连接 |

Nautilus 的 path dependencies 在根 `Cargo.toml` 中指向项目旁的 `../nautilus_trader_quantity_commission`。CI 和容器构建通过 `scripts/bootstrap-deps.sh --pin-ci` 获取 CI 锁定 revision；CI pin 定义于 `.github/workflows/ci.yml` 的 `NAUTILUS_TRADER_REF`。这意味着构建的 Nautilus 源码版本由 sibling checkout/pin 决定，而不是 Docker 或 CLI 自行内嵌一份 adapter。

## 3. 关键实现路径

### 3.1 配置载入与静态解析

CLI 主入口在 `main.rs` 的 `Command::Run` 分支调用 `load_validated_config`。配置模块中的 `load_config` 读取 TOML 并反序列化为 `CliConfigFile`；`resolve_config` 再执行：

- 检查至少有一个 `[[venues]]`，将其解析成 `VenueRuntimeConfig`，并验证 venue ID 唯一；
- 生成核心 `CaptureConfig`，验证 output/lifecycle/queue 等约束；
- 将 instruments、quotes、trades、bars、book 等配置项解析为类型化 `CapturePlan`；
- 解析 option/HIP-4 等 universe 和动态行为，并做 venue/feature/plan 的静态兼容校验。

这一层区分“用户声明的采集意图”和“运行时实现细节”。例如 TOML 中写 bar type，解析后成为 Nautilus 的 `BarType`/本项目 plan spec；之后 Actor 用 plan 发订阅。

### 3.2 Nautilus DataClient 构造与注入

`runner.rs::run_capture_with_plan_and_reports` 是主要组装点：

1. 根据 plan 预备 catalog 路径、解析 metadata 和自定义请求类型。
2. 创建 `CatalogCaptureActorConfig`，并构造 `CatalogCaptureActor`。
3. 以 `LiveNode::builder(trader_id, Environment::Live)` 创建 LiveNode builder，设置名称、cache 与连接/断开/停止时序。
4. 遍历 `config.venues`。对每个启用的 `VenueRuntimeConfig` 分支，构造对应 Nautilus adapter 的 factory 与配置，并调用 `builder.add_data_client(...)`。
5. build LiveNode，把 capture actor 加入 node，记录 run metadata，然后执行 `node.run().await`。

以 Binance Futures 为例，runner 从环境变量读取可选凭证；根据当前 plan 和产品类型构造精简 `BinanceInstrumentProviderConfig`（有明确 instrument 时只加载所需 instrument，否则用默认策略）；然后创建 `BinanceDataClientFactory` 与 `BinanceDataClientConfig`，传入 product type、environment、凭证和 provider，再向 builder 注册。其他 venue 使用自己的 factory/config，例如 Deribit、Bybit、Hyperliquid、Lighter、Extended、Predict 等。

注册时部分 adapter 使用显式 `ClientId`，另一些依赖 Nautilus adapter 的默认 client ID。对于同一 `BINANCE` venue 下可能存在的 Spot/Futures 客户端，runner 另行建立 instrument 到 client 的 route map，避免订阅发给错误 product client。该 route map 交给 Capture Actor config 使用。

编译 feature 是静态边界：相应 `#[cfg(feature = "venue-…")]` 分支只有在 adapter feature 编译进 CLI 后存在。TOML 不能在运行时补齐未编译的 venue。

### 3.3 Capture Actor 订阅与数据回调

`CatalogCaptureActor` 实现 Nautilus `DataActor`（由 `nautilus_common::nautilus_actor` 宏及 Actor/DataActor API 支持）。在 `on_start` 中先 bootstrap instrument definitions、同步计划状态，再执行 `subscribe_plan`。

`subscribe_plan` 对于 quote/trade/bar 等 instrument market data 使用 ready-then-subscribe：如果 instrument 已进入 Nautilus cache，就按该 instrument 对应 client ID 订阅；如果尚未准备好，则加入 pending set，待 instrument callback 到达后补发订阅。这样减少尚未加载 instrument 时过早订阅造成的失败。无 instrument ID 的 custom data 有单独路径；`custom_data_requests` 是 request/poll 型工作，不与订阅型 custom data 混用。

具体市场数据订阅调用 Nautilus Actor 的 `subscribe_quotes`、`subscribe_bars`、`subscribe_trades`、`subscribe_book_deltas` 等 API。Nautilus DataEngine 根据订阅参数、client ID 和 venue client provider 将命令路由到对应 DataClient。交易所 client 连接和协议细节仍由 sibling Nautilus adapter 执行。

DataActor 回调如 `on_instrument`、`on_quote`、`on_bar` 等把收到的数据交给本项目 capture runtime/writer。多个数据 family 分别维护后台 runtime/sink；项目实现 queue、overflow policy、分段或 chunked 写入、flush/seal、writer 错误和指标。由此数据流可概括为：

```text
TOML
  -> CliConfigFile
  -> EffectiveConfig + CapturePlan
  -> venue-specific DataClientFactory + DataClientConfig
  -> Nautilus LiveNode / DataEngine
  -> subscribe command routed to venue DataClient
  -> exchange WebSocket/REST
  -> Nautilus DataActor callback
  -> capture runtime queues/writers
  -> Nautilus-compatible Parquet catalog
```

### 3.4 连接、生命周期和停止

LiveNode 启动时由 Nautilus 管理注册的 DataClients 并连接。runner 当前只得到 node 生命周期结果；实际失败日志中，某些 Nautilus DataEngine 版本会输出类似 `Failed to connect data client <id>: connection failed` 的汇总，未必包含底层 socket/TLS/DNS/代理错误细节。

运行时间由 config 的 `capture_seconds` 决定；`0` 表示持续运行。runner 同时等待时长/信号或 pressure monitor，并在结束时调用 node stop。Nautilus Actor 收到停止生命周期后执行 `CatalogCaptureActor::on_stop`，取消动态任务与 timer，停止/flush/seal writer runtime，收集最终指标和错误。SIGINT/SIGTERM 的具体接管方式需结合当前 Tokio signal helper 和 LiveNode actor/node 版本确认，不应仅从 shell 信号名称推断 flush 一定完成。

## 4. 构建和运行所需条件

### 源码与工具链

- checkout 包含 catalog_capture 主仓库；path sibling `nautilus_trader_quantity_commission` 必须在相邻位置，或由 bootstrap 脚本建立。
- `rust-toolchain.toml`、Makefile、CI 对工具链/固定 Cargo wrapper 有约定；应优先使用 `scripts/cargo.sh`/Makefile，而非未固定版本的系统 cargo。
- Nautilus sibling revision 必须和希望复现的开发/CI版本一致。`--pin-ci` 会切换到仓库 CI pin，不等同于使用当前本地 sibling HEAD。
- build features 必须含配置中用到的 venue。当前常用 cloud capture release 默认 feature 集由 Makefile/runner wrapper 约定为 `venue-binance,venue-deribit,venue-hyperliquid,venue-lighter`；CLI crate 自身 Cargo 默认 feature `all-venues` 则是另一种更大的图。

### 网络与代理

这是当前值得重点关注的限制。仓库 CLI 和 runner 内没有看到统一的 HTTP/SOCKS proxy 配置对象，也没有在组装 DataClientConfig 时向各 venue 注入统一代理参数。`main` 会尝试加载 dotenv 文件，但 dotenv 只能将变量放进进程环境，并不保证每个 Nautilus adapter/http/websocket transport 会自动读取并遵循 `HTTP_PROXY`、`HTTPS_PROXY` 或 `ALL_PROXY`。

因此，发生 `Failed to connect data client …: connection failed` 时，单凭现有汇总日志无法判定是 DNS、TCP、TLS、WebSocket 握手、venue endpoint/网络可达性还是代理未被该 transport 使用。代理支持需要沿具体 Nautilus venue adapter 的实际 HTTP/WebSocket connector 追踪和验证，不能仅靠在 shell 中设置 proxy env 变量就假设已生效。

此外，当前 build/use wrapper 的通用网络代理（Cargo/Git 下载）与运行时 venue client 出站代理是两个不同问题。前者能下载源码或 crates，不意味着后者能通过代理访问行情服务。

## 5. 当前边界和待核实点

1. **组装是集中式且按 venue 分支展开。** `runner.rs` 同时承担 LiveNode orchestration、各 venue factory/config 组装、credential injection 和部分 routing。新增 venue 容易扩展该 match 分支，但需要同步 config parse、feature gate、route、validation 和测试。
2. **DataClient 创建失败与连接失败是不同阶段。** `add_data_client`/`builder.build()` 可能在启动前因配置、缺失凭证或重复 client 注册返回错误；网络连接通常发生在 node run 生命周期内，错误可能被 DataEngine 汇总。
3. **Nautilus负责传输及协议实现。** 本项目可以控制 adapter config 对外暴露的字段，但不能在没有 Nautilus adapter支持时，仅通过 Capture Actor 改变 socket proxy/TLS行为。
4. **统一错误上下文不足。** 当前项目层需要验证能否获取 client-level error source 并将底层错误链写入日志。若 Nautilus 在 DataEngine 层已将错误降为无源的 generic failure，则应在 Nautilus connector/client 源头加诊断或修复，单改本项目外层日志可能无济于事。
5. **代理能力未证实。** 当前仓库代码检索未发现显式代理配置；仍需对准确的 CI/local Nautilus revision，检查 Binance Futures HTTP 和 WebSocket 所用 connector，以及其他目标 venue 是否用不同 transport。需要通过可控代理做端到端测试才能声明支持。
6. **控制面与数据面应区分。** YAML/TOML校验成功只证明配置结构和静态 feature/venue 校验通过，不证明 DNS、TLS、HTTP REST、WebSocket 连接成功，更不证明 catalog 收到数据。

## 6. 建议的流程设计

建议将未来改进组织成可观察、可替换的阶段，而不是把协议逻辑迁移到 catalog_capture：

### 阶段 A：静态解析和 fail-fast 验证

`TOML -> EffectiveConfig -> CapturePlan -> feature/credential/route validation`。在任何运行前，报告实际采用的 venue、environment、client ID、产品类型、instrument 数量、凭证是否存在（不打印秘密）和 adapter feature。错误应该带 config 路径、venue id 与字段路径。

### 阶段 B：DataClient 组装边界

短期保留 runner 按 venue 组装方式，明确一个内部 builder helper 的契约：输入为 `VenueRuntimeConfig + CapturePlan + credential source + optional transport settings`，输出为对 LiveNode builder 注册的 client。helper 不复制 Nautilus adapter，不持有运行期行情状态。

如果后续 venue 数量继续增长，再考虑将每个 venue 组装拆到按 feature gate 编译的模块（例如 `client_builders/binance.rs`、`deribit.rs`），并由小型 registry/dispatch 协调。不要为了抽象而引入动态插件系统；Cargo feature 和 Nautilus factory类型当前本来就是编译期静态依赖。

### 阶段 C：连接就绪与诊断

将“node constructed”“client connected”“instrument loaded”“subscription acknowledged/market data observed”区分为不同状态。为 Binance 连接建立最小探针序列：

1. 记录 effective endpoint/environment 与 HTTP/WebSocket transport 类型，不记录凭证；
2. 单独验证 DNS/TCP/TLS/REST 和 WebSocket 握手；
3. 保留错误链的来源、错误种类、目标 host、阶段和重试次数；
4. 若启用代理，记录代理是否配置、connector 是否实际采用（不输出敏感 proxy URL）及代理握手失败原因；
5. 设定 bounded reconnect/backoff 与 startup readiness deadline，区分临时重连和启动最终失败。

这些诊断应尽量放在 Nautilus client/connector 边界，因为它最接近底层错误。CLI runner 可补充 venue/config context，但不应声称它能捕获 transport 内部没有上报的原因。

### 阶段 D：运行数据路径

`client connected -> instrument definitions in cache -> actor ready-then-subscribe -> market data callbacks -> bounded writer queues -> Parquet flush/seal -> run quality outcome`。每一处应有可观察指标：连接状态、订阅数、收到记录数、queue/drop、write errors、partition seal 和最终 run status。现有 capture runtime 已覆盖其中相当一部分队列/写入指标，venue连接级 readiness 和诊断需要另行确认。

### 阶段 E：优雅停止

统一停止触发源（capture deadline、OS signal、pressure policy、致命 writer failure）到 node/actor shutdown；停止新订阅与动态刷新，停止 writers，等待 flush/seal，写最终 quality record。对每个停止路径分别测试 bounded completion，确保 Docker stop timeout 与实际写入 flush 时间匹配。

## 7. 关键文件索引

- CLI dispatch：`crates/catalog-capture-cli/src/main.rs`，`Command::Run` 分支及 `load_validated_config`。
- TOML schema/resolve：`crates/catalog-capture-cli/src/config/mod.rs`；venues 与 capture plan 子模块在同目录。
- Nautilus client/LiveNode 组装：`crates/catalog-capture-cli/src/runner.rs`，`run_capture_with_plan_and_reports`，venue `add_data_client` 分支。
- Capture Actor config与数据回调：`crates/catalog-capture-runtime-adapter/src/actor/mod.rs`。
- 订阅、ready-then-subscribe、start/stop：`crates/catalog-capture-runtime-adapter/src/actor/lifecycle.rs`。
- Data family 与订阅意图：`crates/catalog-capture-core/src/plan.rs`。
- Venue dependency path：根 `Cargo.toml`；CLI feature gate：`crates/catalog-capture-cli/Cargo.toml`。
- Nautilus revision pin：`.github/workflows/ci.yml`；bootstrap：`scripts/bootstrap-deps.sh`。
- 现有运行入口：`Makefile`、`scripts/run-capture-service.sh`。

## 8. 供审查的问题

1. 这份文档的重点是否与预期一致：解释“本项目怎样用 Nautilus adapters 构建客户端及采集链路”，而不是提出把客户端协议实现迁入本仓库？
2. 是否需要将 Binance proxy/connection diagnosis 扩为单独设计文档，先针对当前 Nautilus pin 追踪真实 connector？
3. 是否接受“短期集中组装、长期可按 venue 拆内部 builder”作为建议，还是希望立即规划代码重构？
4. 生命周期章节对信号、连接和停止语义做了谨慎区分；是否希望后续对 Nautilus 实际版本进行源码级核实后补齐时序图？
