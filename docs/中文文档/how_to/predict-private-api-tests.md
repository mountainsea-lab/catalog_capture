# Predict 私有 API 校准

日常开发使用离线测试；凭据和交易场所校准则使用显式选择的只读探针。订单写入运行是另一项需要监督的操作。当前 API 支持范围和所有权见[适配器契约](../predict-execution-adapter-design.md)；测试分层和 fixture 策略见[测试指南](https://github.com/mountainsea-lab/catalog_capture/blob/main/crates/nautilus-predict/tests/README.md)。

## 本地配置

仅在本地文件尚不存在时创建它：

```bash
mkdir -p env
[ -e env/predict-execution.toml ] || cp examples/predict-execution.toml.example env/predict-execution.toml
chmod 600 env/predict-execution.toml
```

API 密钥文件单独配置。请保持两个文件私密，并确保 Git 忽略它们。不要在文档中放入钱包地址、私钥、签名或 JWT。

| 字段 | 含义 |
| --- | --- |
| `privy.mode` | 普通钱包使用 `eoa`；Kernel 交易账户使用 `predict_account` |
| `privy.private_key` | 导出的 Privy/所有者私钥；绝不能是助记词 |
| `privy.owner_address` | 可选，用于核对从该密钥派生的地址 |
| `privy.predict_account` | 持有抵押品和头寸的交易账户；EOA 模式下留空 |
| `network.api_key_file` | API 密钥 TOML，相对于执行 TOML 解析 |
| `network.rpc_url` | 支持 EIP-1898 规范区块哈希读取的 BNB RPC |
| `network.environment` | 签名、API 和链身份始终一致使用的网络 |

本指南中请保持 `test.allow_order_writes = false`。十进制财务限制使用带引号的 TOML 字符串。市场、代币 ID、结果、价格和数量在运行时发现或计算，而不是配置为固定市场 ID。

## 签名钱包和交易账户

在 `predict_account` 模式下，导出的所有者密钥为独立的 Predict 交易账户签署身份验证和订单。JWT 身份、订单 maker/signer 及余额读取均指向该交易账户。所有者钱包可能没有余额，而交易账户中有资金。

```toml
[privy]
mode = "predict_account"
private_key = ""
owner_address = ""
predict_account = ""
```

在 `eoa` 模式下，将 `predict_account` 留空。从密钥派生的地址同时作为签名身份和交易身份。可选的所有者防护在任一模式下都会检查密钥。使用 Predict Account 时，官方 SDK 会验证 Kernel 所有者。

`/v1/account` 用于验证身份和账户元数据；它不是抵押品余额端点，也不是钱包目录服务。余额校准会在链上读取已配置的交易账户。未经所有权验证，不得假定跨链存款地址就是该账户。

## 只读身份验证和签名

请选择一个具名探针；不要运行整个被忽略的测试集：

```bash
./scripts/cargo.sh test -p nautilus-predict --features execution --locked --test private_api_live mainnet_privy_private_api_and_native_account_read_only -- --ignored --nocapture
./scripts/cargo.sh test -p nautilus-predict --features execution --locked --test private_api_live mainnet_resting_preflight_and_sdk_signing_read_only -- --ignored --nocapture
```

第一个探针执行身份验证、检查账户身份、读取私有订单和持仓、确认钱包主题，并通过 Native Portfolio 初始化报告的现金。签名探针发现参数，并通过私有管道将 Rust 的金额、哈希和签名与官方 Python SDK 比较。它不会提交已签名订单，也不会更改 allowance。

不支持规范区块哈希读取的 RPC 不能用于余额校准；适配器不会组合彼此无关的 `latest` 读取。请保持包含凭据的传输帧/请求头跟踪处于禁用状态。

## 只读续期和查询命令

这些包装脚本通过产品主机和 LiveNode 对 Rust 策略进行身份验证并建立连接。它们的中继允许交易场所读取、身份验证和只读 RPC，同时拒绝订单写入和链上交易。

```bash
uv run --python 3.12 --with predict-sdk==0.0.22 --with websocket-client --with websockets --with python-dotenv --with requests python tests/run_predict_session_readonly.py
uv run --python 3.12 --with predict-sdk==0.0.22 --with websocket-client --with websockets --with python-dotenv --with requests python tests/run_predict_queries_readonly.py
```

使用 `--features execution` 可让任一包装脚本针对数量-费用配置运行。添加 `--output-dir data/predict-validation/<run-id>`，按运行对新的脱敏录制分组。默认目录为已被忽略的 `data/predict-validation/`。两个选项都会保留只读中继限制。

会话探针要求账户为空仓且无活跃订单。两次提前令牌续期会测试钱包订阅 ACK、心跳回显，以及策略 QueryAccount，其规范现金快照会到达 Native 和策略。连接性取决于已认证传输；账户刷新并非额外的交易门控。这样无需等待自然过期即可验证续期路径。

查询探针检查显式 QueryAccount 和 QueryOrder。真实的历史 Canceled 响应会修复刻意设置的陈旧本地状态，重复查询不得重复生成 Native 取消事件。这不是对活跃订单的实时取消。输出会保留协议数量，同时对身份和凭据脱敏；新的录制不会覆盖现有文件。

## 离线重放和受监督执行

若要对现有订单和撮合历史进行有界调查，请使用 crate 录制器：

```bash
uv run --python 3.12 tests/record_predict_order_history_readonly.py --survey
```

Rust 收集器通过阻止写入的中继进行身份验证，针对每个 maker/taker/order 过滤器读取两个各八行的页面，检查已签名订单哈希，并查询最多 24 个不同的历史订单和八个市场。原始响应以及页面上限/结束标记会保存到 `data/predict-validation/order_history_readonly_*` 下的新目录中。不会创建、移除订单，也不会为提交而签名。失败的查询仍视为失败，不会推断为终态。订单列表过滤器支持 OPEN/FILLED；已取消/已过期订单需要已知哈希。后续快照无法恢复缺失的钱包事件，也无法确定是谁发起了取消。在安排另一次实时录制前，请查阅[仍缺失的证据](../reference/predict-validation.md)。

常规回归使用已保存的 JSON 和回环服务，不使用操作员密钥。它们覆盖资源边界、标准拒绝、部分成交、重放去重、净库存、报告现金和策略回调。命令请参阅测试指南。

SDK 有效的数量并不能确定交易场所的最低名义金额。资金支持的适配器验证需要明确的范围、预算、监督和清理。在重复实时用例前，请查阅[现有覆盖范围和测试选择](../reference/predict-validation.md)。已完成的挂单录制可使用 `python3 tests/predict_evidence.py --run <directory>` 离线审查；重新运行监督程序会创建新的实时订单。

协议参考：[官方 SDK](https://github.com/PredictDotFun/sdk)、[订单指南](https://dev.predict.fun/how-to-create-or-cancel-orders-679306m0)、[钱包事件](https://dev.predict.fun/subscription-topics-1915507m0)。
