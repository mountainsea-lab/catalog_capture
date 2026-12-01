# 环境设置

## 前置条件

- 同级目录中的 `../nautilus_trader_quantity_commission` — [安装](../getting_started/installation.md)
- Rust 1.100.1，附带 rustfmt + clippy
- 实时探测可选需要网络

## 一次性设置

```bash
make bootstrap-deps
make install-tools
pip install pre-commit && pre-commit install
make build-release-capture   # 标准四交易场所配置
# or: make build (all-venues debug)
```

## 日常操作

```bash
make test
make fmt
make clippy
make pre-commit
```

提交 PR 前：`make test`、`make clippy`、`make cargo-deny`。

磁盘：运行 `make cache-size` 和 `make clean`，参见[构建大小](../how_to/build_size.md)。

## 依赖固定版本

| 模式 | 行为 |
|------|----------|
| Local | 优先使用已存在的同级仓库；初始化过程可能克隆 `develop` |
| CI | 固定版本 — [安装](../getting_started/installation.md) |

```bash
./scripts/bootstrap-deps.sh --pin-ci
```
