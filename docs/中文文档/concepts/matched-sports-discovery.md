# 匹配体育赛事的发现与记录

产品契约包括自动发现、精确的跨场所匹配、有界的记录选择和订阅交接。操作员入口是[匹配体育赛事采集](../how_to/matched-sports-capture.md)。离线消费者读取已封存的 Native Parquet；采集不包含策略或分析 worker。

## 所有权与流程

```mermaid
flowchart LR
    A[完整的 Predict OPEN 目录] --> B[精确的 PM condition 与 outcome 检查]
    P[Gamma 查询与终态事实] --> B
    B --> U[完整的已验证市场范围]
    U --> C[有界的活跃度补充]
    C --> D[成交量、订单簿与近期执行门槛]
    U --> E[保留有效所有权并检测退出]
    D --> E
    E --> F[现有适配器与已准备的后继者]
    F --> G[按小时封存的 Native Parquet]
```

| 所有者 | 职责 |
| --- | --- |
| Predict HTTP 体育模块 | 完整目录分页、有界活跃度页面、统计信息和公开市场数据 |
| CLI 发现 | 精确等价性、终态事实、活跃度预算和准入排名 |
| 核心配对市场类型 | 配置、condition 身份和显式 token 方向 |
| 限定于 generation 的 inbox | 将最新刷新结果交付给活跃采集 actor |
| 采集 actor | 活跃/准备中所有权、就绪、提升、重试和退役 |
| 现有场所适配器 | 工具定义、订阅、重连和 Native 事件 |
| 核心 sink | 持久化准入、部分/每小时封存和质量元数据 |

连接键为 `(Predict market ID, PM condition ID)`，并带有显式的 `Predict indexSet -> PM asset/instrument` 绑定。标题和 slug 不能替代身份。每个完整比赛和 map/game 都是独立的记录单元。

## 发现与准入相互独立

目录分页必须在 `max_pages` 和 120 秒扫描截止时间内完成。页面预算耗尽、身份/cursor 重复、映射的 Gamma 市场不可读以及 PM 关闭状态未知都会使刷新失败。发现失败后，actor 保留此前完整的市场范围；部分数据绝不表示关闭。

每个安全匹配的配对都会进入已验证市场范围，包括安静市场和补充预算之外的市场。首先排除 PM 24 小时成交量不可用/不足或 PM 订单簿已禁用的新活跃度候选。当此候选池超过 `max_activity_candidates` 时，请求按 `VOLUME_24H_DESC` 排序的有界按标签市场页面。用已验证目录过滤返回的 ID；列表端点不能确立绑定或关闭状态。已确认实时的候选者拥有优先权，包括返回页面之外的候选者。其余候选者在应用统计上限前，使用合并后的按标签位置和稳定 ID。被截断的候选短名单会在选择元数据中显式报告。

仅此有界集合会接收 Predict 市场统计信息，并发请求数最多为八。统计或排名列表失败会推迟受影响的准入，同时保留完整的绑定/终态事实。它不会阻止独立退出。经过双边成交量过滤后，依次按实时阶段、Predict 24 小时成交量、PM 24 小时成交量和稳定 ID 排名。有界的最终短名单会接受订单簿和近期执行检查。未来事件只要通过所有门槛便立即合格；无需预热计时器，也不要求临近开始时间。

Predict YES 和每个 PM outcome 订单簿分别通过价差及每侧自身最优报价绝对区间内的单侧份额深度检查。绝不将互补深度相加。每个场所最新 50 条公开记录用于确定不同的执行秒数和最近执行距今时间，并报告截断情况。这些是有界活跃度信号，并非完整成交额或唯一参与者数量。类别持有者是可选的事件级元数据，不影响准入。这些输入由 REST 提供；网站 GraphQL 并非运行时依赖。

## 类别与市场类型范围

同一套二元 moneyline 实现支持以下标签配置。标签启用发现，并不保证该类别中每个市场都有双边活跃度或安全等价性。添加类别时，应对照 [Predict 标签目录](https://dev.predict.fun/get-all-tags-27399809e0)解析身份。

| 类别 | 标签 | 完整比赛获胜者 | Map/game 获胜者 |
| --- | --- | --- | --- |
| LoL | 84 | 是 | 是 |
| CS2 | 93 | 是 | 是 |
| Dota 2 | 96 | 是 | 是 |
| Valorant | 132 | 是 | 是 |
| HoK | 1803 | 是 | 是 |
| College Football | 16 | 是 | 否 |
| NBA | 78 | 是 | 否 |
| NFL | 45 | 是 | 否 |
| NHL | 79 | 是 | 否 |
| NCAAM | 82 | 是 | 否 |
| Tennis | 85 | 是，使用显式选手别名 | 否 |
| UFC | 177 | 是 | 否 |
| Cricket | 97 | 是，按 condition | 否 |
| MLB | 142 | 是，当存在合格市场时 | 否 |

最多使用八个不同标签。示例涵盖七个体育/电竞标签；配置默认值仅保留 LoL。`include_match_winners` 和 `include_map_winners` 选择完整比赛、map 或两者；至少一个必须为 true。所有候选者仍必须满足受支持的 PM 协议、相同且非空的规则、匹配的市场类型/编号以及无歧义的 outcome 方向。缺少别名仍会被拒绝；不会回退到模糊名称匹配。

价差、总分、让分、回合/击杀和选手命题均被排除。它们的盘口线、时段、单位、平局/push/void 和加时语义需要各自明确的契约。Soccer 不在维护的配置中。

## 完成与交接

体育赛事会重叠，且发布时间、延期时间和完成时间不固定。这里不存在滚动加密预测窗口那样可通过算术计算的下一个 slug 或固定时长到期。每次完整刷新都独立发现潜在后继者和来源终态事实。

退役输入包括 Predict 类别/市场关闭、明确的 parent/map 完成状态、PM 市场关闭以及已识别的 PM 父事件完成。对于 PM `ended`，使用提供的已验证 PM parent 身份，或唯一关联的 parent；要求存在一条匹配的原始事件，其中 `ended=true` 且不存在 `live=true` 冲突。有歧义、缺失或冲突的事件状态不是终态证据。缺失完成字段可能将退役推迟到关闭时。计划时间加上假定时长绝不能证明完成。

排名/活跃度改变时，有效在任者和一个可选准备项保持粘性。完整比赛槽位和每个 map 使用相同的全局容量；不存在按运动或事件划分的配额。新候选者填充空闲槽位，整个 actor 最多额外记录一个准备项。

准备过程复用现有适配器：需要四个已接受定义、三个已订阅记录工具、初始快照和当前可用的订单簿。PM 可用性来自 Native 托管 cache，而不是并行订单簿。准备项立即开始记录。提升之前须经过 sink 刷新屏障；后继者保留其订阅、订单簿和文件，不进行重放/重置。已结束的在任者会在其已知后继者就绪后退役。若没有已准备或合格的后继者，即使已验证市场范围中仍有无关的安静市场，它也会退役。

超时只封存/取消订阅失败的准备项，并应用冷却时间。迟到的元数据无法将其恢复。停止操作会取消两个角色及重试，使 generation 失效，同时保留独立静态所有权。UTC 每小时封存适用于两个角色，并带有 PM checkpoint 基线；退役/停止会封存不完整小时。记录类型和审计输出请参阅操作员指南。

## 验证与限制

离线测试覆盖 fixture 身份/方向、不安全匹配、map 过滤、parent 完成歧义、有界排名分页、活跃度预算保留、统计失败与终态更新并存、首次扫描历史准入、订单簿/历史门槛及确定性排序。actor 测试覆盖粘性所有权、订单簿已填充时的准备交接、超时/重试/迟到回调、generation 隔离以及有数据的每小时/部分文件重放。验证后会删除临时记录。

这些测试确立本地契约，而非持续的场所活跃度、每个类别中的自然实时结算、API 新鲜度或上游无损性。有界短名单可能漏掉其他合格候选者。完整目录/Gamma 工作仍有有限截止时间；排名预选限制的是补充工作，而不是初始身份扫描。未知/未发布的后继者、订阅前缀、重连损失和上游重放去重均不在本地交接保证内。同一 ID 的规则/绑定变化会清除就绪状态；工具计划不变时，仍需明确的新基线策略，才能声称在此类变化间保持连续性。

## 源码索引

- [CLI 发现](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-cli/src/matched_sports.rs)及其选择模块。
- [Predict 体育 HTTP](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-predict/src/http/sports.rs)。
- [核心身份/配置](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-core/src/paired_markets.rs)。
- [运行时 inbox/state](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-runtime-adapter/src/matched_sports.rs)。
- [Actor 交接](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-runtime-adapter/src/actor/matched_sports.rs)。
- [订阅生命周期](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-runtime-adapter/src/actor/lifecycle.rs)。
