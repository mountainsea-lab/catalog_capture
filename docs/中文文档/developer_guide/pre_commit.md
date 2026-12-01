# 提交前检查

钩子采用与 Nautilus Trader 相同的实用子集：常规规范检查、`shfmt` / `shellcheck`、`taplo`、`typos`、`actionlint`，以及本地 `cargo fmt` 和 `cargo clippy`。

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files
# or
make pre-commit
```

`cargo fmt` 使用 stable rustfmt 并设置空配置路径，因此 `rustfmt.toml` 中仅 nightly 支持的选项（`group_imports`、`imports_granularity`）不会导致检查失败；这与 Nautilus Trader 采用相同做法。

Clippy 需要固定版本的同级检出仓库 `../nautilus_trader_quantity_commission`。


## 发布前扫描密钥

本地操作员 TOML 和 `.env` 文件必须保持忽略状态。检查已暂存文件列表，并使用 Gitleaks 扫描即将发布的提交范围：

```bash
gitleaks git --redact=100 --log-opts="origin/main..HEAD"
```

仓库配置扩展了默认规则。它仅允许公开的 Anvil account-0 开发密钥，以及保留的验证摘要中精确的源哈希元数据格式。不要排除整个 fixture 目录，也不要为无法解释的发现创建一揽子基线。扫描报告应保留在本地并进行脱敏。模式扫描结果干净可以作为补充，但不能代替采集器脱敏和对采集数据的审查。
