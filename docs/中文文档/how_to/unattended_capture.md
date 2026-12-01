# 无人值守录制

请从**仓库根目录**运行。优先使用 `examples/` 下的主网公开配置。

## 构建产品二进制文件

设置 `runtime.capture_seconds = 0`，使录制器持续运行，直到收到 `SIGTERM` 或 `Ctrl+C`。构建一次、验证一次，然后直接运行二进制文件。

```bash
./scripts/cargo.sh build --release -p catalog-capture-cli \
  --no-default-features \
  --features venue-binance,venue-lighter,venue-extended

mkdir -p bin
install -m 755 target/release/catalog-capture-cli bin/catalog-capture-cli

./bin/catalog-capture-cli validate \
  --config examples/capture.binance-lighter-extended-btc-sol-perp-books.toml
```

对于其他配置，请将功能列表精确设置为其使用的交易场所。Cargo 功能标志属于构建命令，绝不能传给 `catalog-capture-cli run`。标准配置也可以使用 `make build-release-capture`；当配置包含 Extended 时，请覆盖 `CAPTURE_FEATURES`：

```bash
CAPTURE_FEATURES=venue-binance,venue-lighter,venue-extended \
  make build-release-capture
```

## 使用 nohup 在后台运行

请从仓库根目录运行。直接启动产品二进制文件，而不是 `run-capture-service.sh`：该包装脚本是前台构建/日志辅助工具，其 `tee` 管道的 PID 并不是录制器 PID。`nohup`、分离的标准输入和直接日志重定向，可让录制器在 SSH shell 关闭后继续运行，同时确保 PID 文件指向实际的 Nautilus 进程。

```bash
mkdir -p logs

CONFIG="examples/capture.binance-lighter-extended-btc-sol-perp-books.toml"
NAME="binance-lighter-extended"
LOG_FILE="logs/${NAME}-$(date -u +%Y%m%dT%H%M%SZ).log"
PID_FILE="logs/${NAME}.pid"

if [[ -s "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Recorder already running with PID $(cat "$PID_FILE")" >&2
  exit 1
fi
rm -f "$PID_FILE"

nohup env NAUTILUS_LOG='stdout=Info;is_colored=false' \
  ./bin/catalog-capture-cli run \
  --config "$CONFIG" \
  >"$LOG_FILE" 2>&1 </dev/null &

PID=$!
echo "$PID" > "$PID_FILE"
echo "PID: $(cat "$PID_FILE")"
echo "LOG: $LOG_FILE"
```

当前 CLI 使用 `run`，而不是 `capture`。它不接受 `--log-level`、`--metrics-port`、`--no-default-features` 或 `--features` 作为运行时标志。日志通过 `NAUTILUS_LOG` 环境变量配置；指标在 TOML 中配置。

监控进程和日志：

```bash
PID_FILE="logs/binance-lighter-extended.pid"
ps -p "$(cat "$PID_FILE")" -o pid=,ppid=,sid=,pgid=,etime=,stat=,command=
tail -f "$(ls -t logs/binance-lighter-extended-*.log | head -1)"
```

正常停止进程并刷新/封存活跃的 parquet part：

```bash
PID_FILE="logs/binance-lighter-extended.pid"
PID="$(cat "$PID_FILE")"
kill -TERM "$PID"

for _ in $(seq 1 60); do
  kill -0 "$PID" 2>/dev/null || break
  sleep 1
done

if kill -0 "$PID" 2>/dev/null; then
  echo "Recorder did not stop within 60 seconds; keep $PID_FILE for diagnosis" >&2
  exit 1
fi

rm -f "$PID_FILE"
```

确认日志中出现 `Received SIGTERM` 和 `Capture completed`。正常运行期间不要使用 `kill -9`：这可能留下 `.parquet.part` 文件或丢失缓冲数据。

此方法可以防止 SSH 断开造成影响，但不会在 OOM、机器重启或外部 `SIGKILL` 后重启进程。如果 `ps` 显示 PID 已消失，请手动重启。通用包装脚本仍可用作前台构建/运行辅助工具：

```bash
./scripts/run-capture-service.sh \
  --config examples/capture.multi-venue-mainnet.toml \
  --release
```

## 指标

指标在 TOML 中配置，而不是通过 CLI 端口标志配置。需要监控时，请将以下内容添加到配置中：

```toml
[runtime.metrics]
enabled = true
bind_addr = "127.0.0.1"
port = 9108
refresh_interval_secs = 5
```

然后查询：

```bash
curl -s http://127.0.0.1:9108/metrics
```

## 健康检查

如果 `runtime.metrics.enabled = true`（多交易场所示例）：

```bash
curl -s http://127.0.0.1:9108/metrics | egrep 'rss|dropped|active_partitions'
```

期权集合沿袭关系检查（适用于写入期权解析结果的配置）：

```bash
./scripts/healthcheck-option-universe.sh \
  --config examples/operator/capture.deribit-btc-universe-unattended.toml
```

有关目录检查和清理，请参阅[云端录制](cloud_capture.md)。
