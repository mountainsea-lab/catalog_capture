# 录制与重放 Bullet 公共数据

[BTC 配置](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.bullet-btc-perp.toml)会录制元数据、显式 top-20 L2、聚合成交、标记/指数价格、已结算的每小时总资金费率，以及每五秒一次的资金费率估算。该配置无需凭据。[协议契约](../bullet-public-capture-design.md)定义了序列、精度、时间戳、费率基准和恢复行为。

## 运行录制器

```bash
./scripts/cargo.sh build -p catalog-capture-cli --no-default-features --features venue-bullet
./target/debug/catalog-capture-cli validate --config examples/capture.bullet-btc-perp.toml
./target/debug/catalog-capture-cli run --config examples/capture.bullet-btc-perp.toml
```

该配置会持续运行，直至被停止。如需有限时长的运行，请复制该 TOML，设置 `runtime.capture_seconds`，并使用一个全新的绝对路径 `output.catalog_uri`。[仅资金费率配置](https://github.com/mountainsea-lab/catalog_capture/blob/main/examples/capture.bullet-btc-funding.toml)会录制元数据、已结算费率和估算值，而不订阅市场数据。

## 通过单个 Native BacktestEngine 读取

正常关闭后，直接从 `ParquetDataCatalog` 查询 Native `OrderBookDelta` 和 `TradeTick`。录制的数据流已包含用于恢复的 `CLEAR` 控制项和每小时初始化快照。无需感知窗口的加载器，也无需在重放时注入重置。Native 事件使用 `ts_init` 排序；传递分组批次而非扁平差异时，须保留 `F_LAST` 分帧。

选择启用的验收测试使用普通目录查询和扁平的 Native Delta 输入，并使用一个引擎和一个策略。它会检查回调次数、序列元数据和重建后的订单簿状态；不会下单。

```bash
BULLET_BACKTEST_CATALOG=/absolute/path/data/CATALOG \
BULLET_PLAIN_CATALOG_REPORT=/absolute/path/data/CATALOG/metadata/plain_native_backtest.json \
  ./scripts/cargo.sh test -p catalog-capture-runtime-adapter --test replay_windows \
    recorded_bullet_plain_catalog_runs_in_one_native_engine -- --ignored --nocapture
```

对于全部七个数据族，请使用组合的 Native 编解码器/回读检查。可选的结算选择器要求该事件恰好出现一次，并要求估算值发生滚动：

```bash
BULLET_SOAK_CATALOG=/absolute/path/data/CATALOG \
BULLET_SOAK_SETTLEMENT_NS=EXPECTED_SETTLEMENT_UNIX_NANOSECONDS \
  ./scripts/cargo.sh test -p catalog-capture-cli --no-default-features \
    --features venue-bullet bullet_btc_combined_catalog_readback -- --ignored --nocapture
```

如果运行未跨越结算时点，请省略 `BULLET_SOAK_SETTLEMENT_NS`。报告写入目录中被忽略的 `metadata/` 目录。读取器会检查精度/身份、订单簿完整性、持久化的失效控制、完整的检查点内容、成交唯一性，以及相匹配的标记/指数时间。

对于仅资金费率配置：

```bash
BULLET_FUNDING_CATALOG=/absolute/path/data/CATALOG \
  ./scripts/cargo.sh test -p nautilus-bullet recorded_funding_catalog_readback \
    -- --ignored --nocapture
```

`BULLET_FUNDING_SETTLEMENT_NS` 可选地要求存在指定的结算和滚动。

## 显式重连与结算浸泡测试

使用组合配置的有限时长副本，将场所 ID 设为 `bullet_main`，包含全部七个数据族，并使用一个全新的绝对目录路径。在每小时 UTC 结算之前启动，并在结算后留出足够时间，等待已确认的历史记录出现。选择运行期间的重连时间，并在关闭前至少留出 20 秒。

被忽略的测试框架会调用生产环境的 `run_capture` 并发送 Native 控制器命令。它不会引入生产环境故障注入设置。

```bash
BULLET_SOAK_CONFIG=/absolute/path/capture.bullet-soak.toml \
BULLET_SOAK_RECONNECT_UNIX_NS=FIRST_UNIX_NS,SECOND_UNIX_NS \
  ./scripts/cargo.sh test -p catalog-capture-cli --no-default-features \
    --features venue-bullet bullet_btc_combined_soak -- --ignored --nocapture \
    > /absolute/path/bullet-soak.log 2>&1

python tests/bullet_soak_evidence.py --catalog /absolute/path/data/CATALOG \
  --native-log /absolute/path/bullet-soak.log --prepare-recovery --require-invalidation
```

随后运行上面的两个回读命令。恢复证据要求存在已接受的命令、新 epoch、全部三个物理 ACK、持久化的失效控制和新快照。健康的每小时边界带有初始化项；恢复期间的边界不得带有旧的缓存检查点。

对于显式源数据间隙，生产质量判定仍为不完整。仅当完整故障日志只包含订单簿源数据间隙、没有准入/写入器故障且队列已排空时，浸泡测试框架才接受这一预期结果。成功重启并不能证明交付未曾中断或成交行为正确。

## 可选的独立数据源比较

`tests/bullet_soak_evidence.py` 还会将 Native 回读结果与独立收集的公共响应进行比较。在以下文件中保留精确的十进制字符串和整数 ID：

- `ws.jsonl`：包含 `received_ns` 和已解码 `body` 的信封，或显式 `error`；订阅 `BTC-USD@depth20`、`BTC-USD@aggTrade` 和 `BTC-USD@markPrice`，并每 20 秒发送一次应用层 PING。
- `http.jsonl`：针对溢价指数、资金费率信息和已结算资金费率历史，记录 `request_ns`、`received_ns`、`path`、`status`、已解码 `body`，或 `error`。

```bash
python tests/bullet_soak_evidence.py --catalog /absolute/path/data/CATALOG \
  --native-log /absolute/path/bullet-soak.log --source /absolute/path/data/SOURCE
```

比较会检查共有的成交 ID、预言机发布值和精确的已结算费率。观察器故障和未匹配的观察结果会分别报告；独立连接无法证明 Native 事件覆盖完整。

## 离线回归检查

```bash
./scripts/cargo.sh test -p nautilus-bullet --lib
./scripts/cargo.sh test -p catalog-capture-cli --no-default-features --features venue-bullet
./scripts/cargo.sh test -p catalog-capture-runtime-adapter --test replay_windows
python -m unittest discover -s tests -p test_bullet_soak_evidence.py
```

夹具及其来源记录位于适配器的[测试数据指南](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-bullet/test_data/README.md)。运行产生的目录、日志和测量结果应放在被忽略的 `data/` 中，而不是纳入版本控制的报告中。
