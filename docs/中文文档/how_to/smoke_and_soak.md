# 冒烟测试与浸泡测试

冒烟测试检查连接性和输出是否可读。浸泡测试检查录制器能否在跨越市场和文件边界时持续跟上数据流。

## 冒烟测试（约 30–120 秒）

```bash
python3 tests/probe_option_universe_smoke.py --venue deribit-autorefresh --seconds 30 --cleanup
python3 tests/probe_hip4_smoke.py --seconds 60 --cleanup
```

**默认模式为 segment**（生产模式）。对于需要立即生成目录文件的短时冒烟测试，请显式设置 `mode = "chunked"`，当存在自定义数据时，`validate` / `run` 会输出 **WARNING**。多交易场所或永久运行时优先使用默认的 segment 模式。

HIP-4 和期权集合的 `purge_removed_instruments` 默认为 **true**（通过 Nautilus `Cache::purge_instrument` 清除已滚出的工具，仅影响内存，不影响目录文件）。多日永久运行时请保持启用。

## 浸泡测试配置

| 配置 | VM | 范围 |
|---------|-----|--------|
| rolling | 4C8G | 单交易场所自动刷新；无全链订单簿 |
| research | 4C16G | 更长时间滚动；推迟全链处理 |
| segment | 4C16G | 跨越一个封存边界 |
| heavy | 8C+ | 全链 + 深度；先调优缓冲区 |

```bash
python3 tests/probe_option_universe_soak.py --preset daily-live --seconds 180 --cleanup
make smoke-soak   # 180s daily-live preset
```

## 通过信号

| 信号 | 预期 |
|--------|--------|
| `dropped_items` | 0（或有记录说明） |
| `active_partitions` | 预热后有界 |
| RSS | 低于 VM 预算 |
| 请求指标 | 轮询数/行数增长；超时约为 0 |

通过 `runtime.metrics.enabled` 启用指标。探针选项请参阅[测试指南](https://github.com/mountainsea-lab/catalog_capture/blob/main/tests/README.md)，调查持续积压或 RSS 增长请参阅[内存分析指南](memory_profiling.md)。

## 多交易场所 segment 检查清单（`capture.multi-venue-mainnet.toml`）

重新构建并重启 `catalog-capture-cli` 后：

| 检查项 | 预期 |
|-------|--------|
| BookSummary 磁盘文件 | 一个活跃的 `data/custom/DeribitBookSummary/**/*.parquet.part`，**而不是**每秒生成一个新的已封存 `.parquet` 文件 |
| L2 / 成交 / 报价 | 同上：在 `data/order_book_deltas|trades|quotes/…` 下打开 `*.parquet.part`；稀疏 part 在其行组或分段关闭前可能保持 0 字节 |
| 指标 | 系列 `accepted` ↑；`flushed` 在数秒内 ↑（间隔 + 行配置）；`dropped_items=0` |
| 每个已配置的 UTC 整点 / 关闭 | part 重命名为 `{start}_{end}.parquet`；下一个事件会惰性打开新的 part，因此已退役/稀疏分区不会留下空文件 |
| 故障 | custom 不会永久出现 `background capture worker is not running` |

```bash
# Example: confirm the active BookSummary part exists (size need not grow every poll)
find ./data/multi-venue-mainnet/data/custom -name '*.parquet.part' -ls
curl -s http://127.0.0.1:9108/metrics | grep catalog_capture
```
