# 匹配的体育和电竞市场录制

通过现有的 Nautilus 数据适配器录制相互匹配的 Predict / Polymarket 市场。该示例会发现 LoL、CS2、Dota 2、Valorant、College Football、NBA 和 NFL 的全场比赛胜者市场。每个市场都必须独立通过双边活跃度和订单簿门槛。地图/单局为可选项；足球和非胜负盘（moneyline）类命题不在维护的配置范围内。

该路径负责发现、匹配、选择、订阅、轮转并写入 Native Parquet。它不运行策略，也不在录制后启动分析。Polars 等下游工具会单独读取已封存的文件及相关元数据。

## 运行

从仓库根目录执行：

```bash
./scripts/cargo.sh build -p catalog-capture-cli --no-default-features --features venue-polymarket
./target/debug/catalog-capture-cli validate --config examples/capture.matched-sports.toml
./target/debug/catalog-capture-cli run --config examples/capture.matched-sports.toml
```

`venue-polymarket` 也会启用 Predict 支持。该配置要求恰好一个 Predict 客户端和一个 Polymarket 客户端。Predict 凭据使用现有的[凭据配置](credentials.md)；PM 公开数据不需要交易密钥。配置校验不会获取实时的匹配目录。

该示例会一直运行直到被停止（`capture_seconds=0`）。若要进行有限时长的检查，请复制该 TOML，设置有界的时长，并使用新的 `catalog_uri`。这些文档或测试变更不会启动任何后台录制。

## 选择控制项

| 设置 | 默认值 | 含义 |
| --- | --- | --- |
| `tag_ids` | `[84]` | 最多八个 Predict 类别标签；示例显式扩展了该列表 |
| `include_match_winners` | `true` | 包含全场比赛胜者市场；仅地图配置时请禁用 |
| `include_map_winners` | `false` | 启用时包含显式匹配的地图/单局胜者市场 |
| `max_markets` | `1` | 活动槽位数；有效的在位市场保留其槽位 |
| `preload_next` | `true` | 在交接前最多额外录制一个合格的候选市场 |
| `preparation_timeout_secs` | `30` | 限制等待定义和可用订单簿的时间，并单独限制等待写入器确认的时间 |
| `preparation_retry_secs` | `30` | 在超时或写入失败后，重试某个候选市场前的冷却时间 |
| `refresh_secs` | `30` | 每次发现尝试后的休眠时间，不包括请求本身的耗时 |
| `max_pages` | `100` | 每个标签的页数上限；在未完成时达到上限会使本次刷新失败 |
| `max_activity_candidates` | `256` | 限制统计数据补充的数量，与完整的绑定事实无关；最多八个并发请求 |
| `activity_scan_pages` | `4` | 当活跃度候选池超出预算时，每个标签按成交量排序的 50 行页数；取值 1–20 |
| `observation_timeout_secs` | `30` | 当某个必需的订单簿变得安静后，关闭观测区间 |
| `selection_candidates` | `5` | 每次扫描中接受订单簿/历史检查的最大候选数；启用预加载时至少为 `max_markets + 1`，否则至少为 `max_markets` |
| `min_volume24h_usd` | `100` | 每个交易场所的最低市场级 24h 成交量 |
| `max_spread` | `0.05` | 每个被检查订单簿的最大绝对卖价减买价概率价差 |
| `depth_band` | `0.03` | 用于累加深度的、相对各方向自身最优报价的绝对距离 |
| `min_depth_shares` | `100` | 该区间内每个买/卖方向的最少份额 |
| `recent_trade_window_secs` | `300` | 历史回看窗口；启动时无需等待期 |
| `max_last_trade_age_secs` | `120` | 每个交易场所最新抽样成交的最大存在时间 |
| `min_recent_trade_times` | `2` | 每个交易场所在回看窗口内不同成交秒数的最小值 |

美元、价差、深度和活跃度阈值是临时的可配置准入设置，而不是经过实证校准的交易或执行限制。以前的 `activity_window_secs`、`min_recent_volume_usd` 和 `min_active_intervals`、`prefetch_secs` 和 `near_start_secs` 控制项已被移除；旧的 TOML 键会被拒绝。

### 首次扫描选择

1. 通过 `polymarketConditionIds` 和 Gamma 匹配 REST 目录；保留每个已验证的配对以用于在位市场保留，与准入评分无关。
2. 在获取 Predict 统计数据之前，过滤掉已知 PM 成交量不足/未知或订单簿被禁用的市场。如果剩余候选池超出统计预算，则使用有界的、每个标签按成交量排序的 REST 页面，并优先处理已确认正在进行的候选市场。该候选清单从不移除已验证的所有权。补充数据不可用时会推迟准入。排除双边市场级 24h 成交量未知/不足或 PM 订单簿被禁用的新准入。已确认正在进行的市场享有最高优先级；未来和时间表未知的市场在所有检查通过时可以立即进入。没有开始时间临近程度或前瞻截止限制。
3. 在同一优先级组内，依次按 Predict 24h 成交量、PM 24h 成交量排序，然后按稳定的 Predict ID 升序排序。按该顺序最多检查 `selection_candidates` 个配对。
4. 获取 Predict YES 订单簿以及 PM 两个结果的订单簿。对档位排序，拒绝空的、单边的、交叉/锁定的、无效的或有重复价格的订单簿。每个订单簿都必须通过价差检查以及**两个**近最优深度下限。各订单簿分别检查；互补的流动性从不累加。单个快照无法证明流动性持续存在，报价不变也不意味着数据源损坏。
5. 读取**每个交易场所最新的 50 条公开成交记录**。要求两个交易场所都在多个不同秒数上有近期成交，且最后一笔成交足够新。这些时间戳是已有的历史：准入可以在首次扫描时成功，无需预热定时器。会审计 `has_more`；不会从这个有界页面推断完整的近期美元成交量、精确的成交频率比较或独立参与者数量。证据不足时推迟准入。
6. 合格的候选市场填充空闲槽位。当 `preload_next=true` 时，会额外订阅一个合格的候选市场并将其作为准备市场录制。有效的在位市场在其评分或活跃度下降时仍保持订阅。

有界的候选清单可能会遗漏成交量较低但订单簿更好的市场；如需更广的覆盖范围，请提高其上限。最多同时检查四个配对，每个配对有五个并发只读请求。整个扫描保持 120 秒的预算。API 延迟仍决定首次选择的时间；没有固定的 15 分钟观测等待。

必需的选择数据使用 REST：Predict `/v1/categories`、需要时按成交量排序的 `/v1/markets`、`/v1/markets/{id}/stats`、`/v1/markets/{id}/orderbook`、`/v1/orders/matches`，PM Gamma、CLOB `/book` 以及带 `taker_only=true` 的 Data API `/v2/trades`。Predict 公开成交没有私有签名者过滤。PM 的最新页面使用 API 默认的最小数量；它不是包含所有微小成交的归档。两个交易场所的 Native TradeTick 投影都不用于成交额选择。

可选的 REST `category.stats.holdersCount` 作为 **Predict 事件级上下文**保留。缺失/格式错误的计数保持为未知。它既不是市场级计数，也不会与 PM 分页的代币持有者列表进行比较，并且不会阻止准入。GraphQL 和完整的持有者枚举不是选择的依赖项。在添加这种平局决胜条件之前，需要一个通用的按市场定义的持有者口径。

关于其他标签以及全场/仅地图配置，请参见[类别表](../concepts/matched-sports-discovery.md#category-and-market-type-scope)。仅录制地图时，设置 `include_match_winners=false` 和 `include_map_winners=true`；至少必须启用一种市场类型。容量在所有类别和地图之间全局共享，没有按事件的配额。已满的槽位不会仅仅因为新发现的事件更热门而被替换。

仅凭已过的计划时间并不能证明比赛正在进行。地图的进行中优先级需要显式的当前地图编号；相互冲突的进行中标志会变为未知。退役仍取决于匹配/关闭/目录资格，而不是比分变化。当 `preload_next=true` 时有一个额外的准备槽位；`max_markets` 限制活动槽位数，而匹配市场的总所有权最多为 `max_markets + 1`。参见[选择与交接](../concepts/matched-sports-discovery.md)。

## 匹配契约

准入要求一个有效的 `polymarketConditionIds` 值、一个精确的目标条件、本地支持的 PM 协议版本（`v1`）、兼容的市场类型，以及在空白规范化之后完全相同的非空规则。地图/单局编号必须一致；显式标记为已结束的状态会被排除。

每个 Predict `indexSet` 都通过结果名称和显式的队伍别名绑定到唯一的 PM 资产。类别和结果的 `variantDetails` 可以提供这些别名。缺失或含义不明确的方向会被拒绝：数组位置、第一个结果以及模糊的队名猜测都不是回退手段。如果提供了 PM 父事件标识，它也必须一致。

actor 通过 Native 适配器请求缺失的定义。在写入器异步确认全部四个定义分区之后，actor 发送新的市场数据订阅。写入失败使用现有的定义重试路径。共享的静态订阅会继续，而不会被再次发送。

## 录制的数据

| 交易场所 | 定义 | 市场数据 |
| --- | --- | --- |
| Predict | YES 和 NO | 仅 YES（`indexSet=1`）的 `OrderBookDepth` 和 `TradeTick` |
| Polymarket | 两个结果资产 | 每个资产的 `OrderBookDeltas` 和 `TradeTick` |

因此，一个配对有四个定义和三个市场数据工具。PM 的两个结果数据流都会保留；不要假设它们的 tick 相互独立或完全镜像。该录制器不会对跨结果的成交进行去重。维护的 PM 适配器为该配置计算有效增量：后续的完整订单簿会生成净变化，而不是重复未变化的订单簿。它不是原始 WebSocket 数据包归档。初始/恢复快照仍作为基线。

文件使用 Native 目录分区：

```text
data/order_book_depths/<Predict YES instrument>/...parquet
data/order_book_deltas/<PM outcome instrument>/...parquet
data/trades/<instrument>/...parquet
data/binary_option/<instrument>/...parquet
```

工具布局由 Native 工具类型控制；参见[目录布局](../concepts/catalog_layout.md)。该示例在 UTC 整点边界封存市场数据分段。退役和关闭会封存不足一小时的部分；恢复或资源限制可能会创建额外的分段。刷新间隔会写入缓冲的字节，但其本身并不定义文件边界。

请读取已封存的 `.parquet`，而不是活动中的 `.part.parquet`。文件边界和回放连续性是不同的概念：按小时封存并不意味着数据源存在缺口，而恢复也不能被伪装成连续数据。

## 轮转与质量

发现会反复列出目录，而不是推导下一个 slug 或假设固定的比赛时长。当有空闲槽位时，可以选择新的和时间重叠的事件，而无需等待无关事件结算。完整的成功结果会保留有效的在位市场并填充剩余槽位。失败/不完整的身份发现会保留之前的集合。准入统计或排序列表请求失败时会保留完整的绑定事实，并且不会阻止独立观察到的终态更新。当父事件标识明确且 `live=true` 不冲突时，已识别的 PM 父事件 `ended=true` 也会排除该市场。缺失的终态字段会推迟到显式关闭；从不猜测比赛时长。成功返回的空集合会移除动态订阅。

只要准备市场保持有效，actor 就会持续保留它。其四个工具定义使用现有的元数据请求；Predict YES 和 PM 两个结果数据流通过维护的适配器订阅。准备市场的数据会立即录制到正常的 Native Parquet 分区（包括成交），而不是缓冲到晋升时再回放。

就绪要求：全部四个定义已确认、录制数据流已订阅、三个订单簿各自都有初始快照，并且订单簿可用（双边且未交叉）。PM 订单簿的可用性来自托管的 Native 缓存；actor 不会构建并行的订单簿。在晋升之前，写入器会异步确认候选市场的定义、订单簿和成交分区。actor 在等待期间继续录制，并在晋升前重新检查候选市场的身份和订单簿可用性。确认覆盖到 sink 的投递。已封存的文件在写入器关闭其 Parquet 文件尾后才可用。确认失败或超时将遵循准备重试冷却时间。随后，已结束的在位市场会退出，其不完整的文件会被封存；准备市场保留其订阅、订单簿状态和打开的文件。下一个普通增量会被录制，无需重置或回放历史。按小时封存同样适用于活动市场和准备市场，并带有 PM 检查点基线。

准备过程的超时独立于发现刷新。actor 只退出并封存失败的候选市场，经过冷却后可能尝试另一个排序后的候选市场。迟到的元数据无法恢复已退役的订阅。之后有效的快照可以完成一次重试；仅有元数据或空订单簿则不行。只要仍有已准备或合格的后继市场可用，旧市场就会保留；无关的安静目录条目不会推迟退役。缺失/尚未发布或不合格的后继市场无法被预加载。sink 错误不会授权晋升。

准备过程在活动预算之外最多增加四个定义、三个数据工具和六个市场数据订阅。启动时的估算包含这部分预留。如果提高 `max_markets`，请增大分区限制。停止会取消两种角色及其重试，同时保留任何独立配置的静态所有权。使用 `preload_next=false` 可恢复之前有界的仅活动模式。

当准备的数据流就绪时，这消除了本地交接时的启动缺口；它并不能证明上游无损，也不覆盖订阅之前的事件。安静的订单簿可以关闭其观测区间，而不代表数据流损坏。`prepared` 比 `comparable_open` 更强：前者要求元数据和订单簿可用，而后者只是近期的回调观测。仅排名变化不会驱逐有效的活动或准备市场。

请将以下运行时输出与录制数据一起保留：

- `matched_sports_capture.jsonl`：代次、准入、退役、发现结果、准备/就绪/超时/晋升状态转换、24h 成交量/订单簿摘要以及观测状态转换；
- `metadata/capture_quality.jsonl`：准入/持久化错误和运行状态；
- Native 连续性元数据和工具定义：重建所需的上下文。

`comparable_open` 仅表示所有三个配置的订单簿近期都被观测到，并且要求有初始快照。它并不保证订单簿非空、未交叉、可成交，也不保证上游无损或交易场所时钟对齐。

离线检查只需要固定的测试夹具和临时目录：

```bash
./scripts/cargo.sh test -p catalog-capture-cli
./scripts/cargo.sh test -p catalog-capture-runtime-adapter matched_sports
./scripts/cargo.sh test -p nautilus-predict http::sports
```

对于已录制的 PM 工具，请使用现有的 `validate-order-book` 命令。匹配测试不需要历史录制、研究快照或分析导出。
