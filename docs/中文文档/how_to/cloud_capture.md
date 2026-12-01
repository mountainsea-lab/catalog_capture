# 长时间运行的市场数据录制（云端 / 裸机）

从**仓库根目录**运行。数据位于 `./data/` 下（已被 gitignore）。无需系统级安装。

## 0) 前置条件

```bash
# Ubuntu/Debian example
sudo apt-get update
sudo apt-get install -y build-essential pkg-config libssl-dev curl git clang

curl https://sh.rustup.rs -sSf | sh -s -- -y
source "$HOME/.cargo/env"
rustup toolchain install 1.100.1
rustup default 1.100.1
```

需要能够出站访问已配置交易场所的主网（HTTPS/WSS）。默认的多交易场所配置使用公开数据，不需要 API 密钥；Predict 和 Binance Spot SBE 配置还需要挂载凭据，详见[凭据](credentials.md)。

## 1) 克隆并初始化

```bash
mkdir -p ~/work && cd ~/work
git clone https://github.com/graceyangfan/catalog_capture.git
cd catalog_capture

# Needs sibling ../nautilus_trader_quantity_commission
make bootstrap-deps
# optional CI pin: ./scripts/bootstrap-deps.sh --pin-ci
```

## 2) 构建产品二进制

```bash
# Default cloud feature set; override CAPTURE_FEATURES for a smaller venue set.
make build-release-capture

# Inspect or clear this project's local and central build cache
# make cache-size
# make clean
```

参见[构建体积](build_size.md)。

## 2a) 创建部署包

请在目标云端操作系统和架构上运行。该脚本会构建原生 release 二进制，包含一个 TOML 配置和运行时服务辅助脚本，然后写出一个不含 `target/` 或源代码的小型部署包：

```bash
./scripts/package-cloud.sh \
  --config examples/capture.multi-venue-mainnet.toml
```

对于其他配置，除了传入其配置文件外，还要传入匹配的 feature 集；打包器会在创建归档之前，用生成的二进制校验该配置：

```bash
./scripts/package-cloud.sh \
  --config examples/capture.predict-native.toml \
  --features venue-predict
```

将生成的 `dist/catalog-capture-cloud-*.tar.gz` 及其 `.sha256` 文件传输到服务器，校验并解压：

```bash
sha256sum -c catalog-capture-cloud-*.tar.gz.sha256
tar -xzf catalog-capture-cloud-*.tar.gz
cd catalog-capture-cloud-*/
./scripts/run-capture-service.sh --config config/capture.toml --prebuilt
```

打包的二进制是构建该部署包的机器的原生二进制；有意不尝试交叉编译。

## 3) 校验

```bash
./bin/catalog-capture-cli validate \
  --config examples/capture.multi-venue-mainnet.toml
```

### 独立的 HIP4 和 Predict 录制器

运行两个独立的进程，各自使用项目中被忽略的 `data/` 目录下的独立目录。HIP4 会发现 BTC 每日 YES/NO 工具，并将报价/成交与 Binance BTC USD-M 永续合约的 L2/成交一起，按 UTC 小时写入 `data/hyperliquid-hip4-btc-daily/` 下的文件。永续合约订阅使用 `depth = 50`，选择的是 `btcusdt@depth@0ms`，而不是部分快照数据流。Predict 会发现 BTC、ETH 和 BNB 各自的 5m 和 15m 市场，并在 `data/predict-crypto-updown/` 下独立封存原生 YES 深度和成交分区，不使用自定义 Snapshot 文件。原生分段（包括对应的 BTC/ETH/BNB Binance Spot SBE L2/成交）同样按小时封存。Predict 没有 Futures 数据源；HIP4 没有 Spot SBE 数据源。

按照[凭据](credentials.md)中的说明配置本地 Predict API 密钥和 Binance Spot SBE Ed25519 凭据；HIP4 和 Binance Futures 的公开数据录制不需要密钥。切勿将凭据添加到录制配置或部署归档中。

```bash
CAPTURE_FEATURES=venue-binance,venue-hyperliquid,venue-predict make build-release-capture
./bin/catalog-capture-cli validate \
  --config examples/capture.hyperliquid-hip4-btc-daily.toml
./bin/catalog-capture-cli validate \
  --config examples/capture.predict-crypto-updown.toml
# Terminal/service 1:
./bin/catalog-capture-cli run \
  --config examples/capture.hyperliquid-hip4-btc-daily.toml
# Terminal/service 2:
./bin/catalog-capture-cli run \
  --config examples/capture.predict-crypto-updown.toml
```

每个进程会一直运行直到被停止。使用 Ctrl+C 或 `kill -TERM <pid>`，并等待出现 `Capture completed`，以确保每个活动文件都已封存。每个目录只运行一个写入进程。打包时，请使用各自匹配的 feature 分别打包每个配置（HIP4 使用 `venue-hyperliquid,venue-binance`，Predict 使用 `venue-predict,venue-binance`）。

## 4) 简短冒烟测试

```bash
CAPTURE_SECONDS=120 ./scripts/run-mainnet-capture.sh \
  examples/capture.multi-venue-mainnet.toml

find data -type f \( -name '*.parquet' -o -name '*.jsonl' -o -name '*.json' \) | head
du -sh data/*
```

## 5) 使用 nohup 无人值守运行

```bash
mkdir -p logs
CONFIG="examples/capture.multi-venue-mainnet.toml"
NAME="multi-venue"
LOG_FILE="logs/multi-venue-$(date -u +%Y%m%dT%H%M%SZ).log"
PID_FILE="logs/multi-venue.pid"

nohup env NAUTILUS_LOG='stdout=Info;is_colored=false' \
  ./bin/catalog-capture-cli run \
  --config "$CONFIG" \
  >"$LOG_FILE" 2>&1 </dev/null &
echo $! > "$PID_FILE"

# Check the actual recorder PID
ps -p "$(cat "$PID_FILE")" -o pid=,ppid=,sid=,pgid=,etime=,stat=,command=

# Stop (flush / seal)
kill -TERM "$(cat "$PID_FILE")"
```

请直接启动二进制；不要将 `scripts/run-capture-service.sh` 放到后台运行。该包装器是一个前台构建/日志辅助脚本，它的 PID 不是录制器的 PID。CLI 子命令是 `run`；`--features` 等 Cargo 选项属于构建命令，而不是运行时命令。发送 `SIGTERM` 后请等待 `Capture completed`。切勿对正在运行的录制器使用 `kill -9`。

`nohup` 可以防止 SSH 断开带来的影响。它不会在 OOM、重启或外部 `SIGKILL` 之后自动重启；如果二进制的 PID 退出，请手动重启。

## 6) 监控

```bash
# The config must contain [runtime.metrics] enabled = true.
curl -s http://127.0.0.1:9108/metrics | egrep 'rss|dropped|active_partitions|flush'
tail -f logs/*.log
```

## 7) 目录布局（Nautilus）

```text
./data/<catalog>/data/{instruments,quotes,trades,order_book_deltas,…}/…
./data/<catalog>/data/custom/<CustomDataType>/…
```

可选的 `metadata/` 仅用于运维溯源。参见[目录布局](../concepts/catalog_layout.md)。

| 时钟 | 行为 |
|-------|----------|
| 动态标的范围刷新 | 在配置启用时，取消旧订阅 / 订阅新标的 |
| 分段封存 | 按配置的轮转边界（`capture.multi-venue-mainnet.toml` 使用每个 UTC 整点） |

## 8) 清理

```bash
./scripts/cleanup-tmp-captures.sh
./scripts/cleanup-tmp-captures.sh /tmp
```
