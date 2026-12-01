# 中文文档

Catalog Capture 将市场数据写入 **NautilusTrader Rust `ParquetDataCatalog`** 标准布局。

本目录是 `docs/` 英文文档的中文镜像，按 Divio 文档体系分为入门、概念、操作指南和参考文档，协议设计记录单独列出。译文以仓库当前的 Rust 1.100.1、NautilusTrader 0.70.0 源码和配置为准。命令、路径、配置键、API 名称和 URL 保持英文原文。

## 入门

| 文档 | 用途 |
|-----|------|
| [安装](getting_started/installation.md) | 同级 `nautilus_trader_quantity_commission`、工具链与构建 |
| [快速开始](getting_started/quickstart.md) | 配置验证与首次运行 |
| [配置示例](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/README.md) | TOML 配置方案 |

## 操作指南（运维）

| 文档 | 用途 |
|-----|------|
| [云端采集](how_to/cloud_capture.md) | 克隆、构建、无人值守主网采集与监控 |
| [多场所／HIP-4 风格采集](how_to/hip4_capture.md) | 数据流、轮换时钟与 BookSummary 频率 |
| [Lighter XEMM 采集](how_to/lighter_xemm_capture.md) | Lighter 与 Robinhood Chain L2、成交和资金费率 |
| [Lighter 二元期权](how_to/lighter-binary-capture.md) | BTC/ETH Up/Down 发现、五类数据录制与 catalog 读回 |
| [Predict 市场数据采集](how_to/predict-market-data.md) | 原生 YES 深度／成交、轮换及可选 Binance SBE L2 |
| [配对体育赛事采集](how_to/matched-sports-capture.md) | Predict／Polymarket 配对、录制选择与事件轮换 |
| [Predict 私有 API 校准](how_to/predict-private-api-tests.md) | 本地 TOML、自动发现、SDK 一致性与原生只读校准 |
| [构建缓存和磁盘占用](how_to/build_size.md) | `target/` 较大的原因及精简发布构建 |
| [无人值守采集](how_to/unattended_capture.md) | 长期运行进程 |
| [场所凭据](how_to/credentials.md) | 公共访问与环境变量密钥 |
| [从 Catalog 进行 Rust 回测](how_to/rust_backtest_from_catalog.md) | 使用原生编解码器读取独立回放窗口 |
| [冒烟测试与浸泡测试](how_to/smoke_and_soak.md) | 实时探测 |
| [Bullet 采集](how_to/bullet-capture.md) | 公共 BTC 录制、重连检查与直接 Native 回测 |
| [采集器内存分析](how_to/memory_profiling.md) | 队列压力、堆快照和轮换验证 |

## 概念

| 文档 | 主题 |
|-----|------|
| [架构](concepts/architecture.md) | 分层与产品边界 |
| [Catalog 布局](concepts/catalog_layout.md) | 官方 `data/{type}/{id}/…parquet` 布局 |
| [自定义数据](concepts/custom_data.md) | 订阅与请求 |
| [刷写与轮换](concepts/flush_and_rotation.md) | 缓冲与刷写方案 |
| [分段生命周期](concepts/segment_lifecycle.md) | 在墙上时钟边界封存文件 |
| [配对体育赛事发现](concepts/matched-sports-discovery.md) | 当前选择／交接约定、限制与改进优先级 |

## 设计记录

这些文档记录协议证据、不变量和实现边界，不是运维操作手册。

| 文档 | 范围 |
|-----|------|
| [Extended 公共适配器](extended-public-capture-design.md) | RPC v2 协议与实时生命周期 |
| [Bullet 公共适配器](bullet-public-capture-design.md) | SDK 权威性、序列／恢复、Parquet 控制与资金费率语义 |
| [Predict 执行适配器](predict-execution-adapter-design.md) | 订单、钱包事件、对账与执行生命周期 |

## 开发者指南

| 文档 | 主题 |
|-----|------|
| [环境配置](developer_guide/environment_setup.md) | 本地开发流程 |
| [提交前检查](developer_guide/pre_commit.md) | Git hooks |
| [实时适配器](developer_guide/realtime-adapters.md) | 所有权、批次接纳、源订单簿与响应式分派 |

## 参考

- [CLI 参考](reference/cli.md)
- [Predict 适配器测试](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-predict/tests/README.md)
- [库存单位佣金](reference/quantity-commission.md)
- [Predict 执行内部机制](reference/predict-execution-internals.md)
- [Predict 适配器验证](reference/predict-validation.md)
- 核心 API：[crates/catalog-capture-core/README.md](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/catalog-capture-core/README.md)

## 脚本

| 脚本 | 作用 |
|------|------|
| `scripts/bootstrap-deps.sh` | 准备同级 `nautilus_trader` |
| `scripts/run-mainnet-capture.sh` | 构建精简发布版本并运行，默认使用多场所配置 |
| `scripts/run-capture-service.sh` | 通用长期运行与日志记录 |
| `scripts/cleanup-tmp-captures.sh` | 清理 `./data` 或 `/tmp` 冒烟测试目录 |
| `scripts/optional-user-service.sh` | 可选的用户级 systemd／launchd 服务 |
