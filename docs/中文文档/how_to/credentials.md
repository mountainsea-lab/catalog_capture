# 交易场所凭据

通用交易场所适配器使用两种模式：

| 模式 | 适用情况 | 数据客户端 |
|------|------|-------------|
| **公开**（默认） | 没有环境变量密钥，或密钥对不完整 | `api_key` / `api_secret` = `None` |
| **已认证** | 环境中有完整的密钥对 | 注入 key + secret |

通用交易场所配置中从不包含机密信息。Binance Spot SBE 和 Predict 是必须提供凭据的数据源；它们使用下文所述的专用、已被忽略且经过权限检查的 TOML 文件。

## 公开模式（常见情况）

无需任何操作。保持 API 环境变量未设置即可。[Prophet 录制配置](prophet-capture.md)使用匿名的 Binance Pick 市场数据。

```bash
./scripts/cargo.sh run -p catalog-capture-cli -- run --config examples/capture.deribit-dvol.toml
```

## 已认证模式

同时设置 key **和** secret（OKX 还需要 passphrase）：

```bash
export DERIBIT_API_KEY='...'
export DERIBIT_API_SECRET='...'
```

| 交易场所 | 环境变量 |
|-------|----------|
| Binance（非 SBE） | `BINANCE_API_KEY` + `BINANCE_API_SECRET` |
| Deribit | `DERIBIT_API_KEY` + `DERIBIT_API_SECRET` |
| Bybit | `BYBIT_API_KEY` + `BYBIT_API_SECRET` |
| OKX | `OKX_API_KEY` + `OKX_API_SECRET` + `OKX_API_PASSPHRASE` |
| Hyperliquid | `HYPERLIQUID_PRIVATE_KEY` |

可选的按 `[[venues]].id` 覆盖：

```bash
export CAPTURE_VENUE_DERIBIT_MAIN_API_KEY='...'
export CAPTURE_VENUE_DERIBIT_MAIN_API_SECRET='...'
```

只有**完整**的密钥对才会被使用。只有 key 没有 secret（或反之）→ 公开模式。

## Binance Spot SBE 例外

`kind = "binance_spot"` 有意**不会**回退到公开 JSON 数据流。它录制 SBE 数据流，因此需要完整的 Binance **Ed25519** 密钥对。可以设置常规的 Binance 变量、使用按 id 限定的密钥对，或者创建专用的、已被忽略的 TOML 文件：

```bash
export CAPTURE_VENUE_BINANCE_SPOT_SBE_API_KEY='...'
export CAPTURE_VENUE_BINANCE_SPOT_SBE_PRIVATE_KEY='...'
```

该密钥必须具有访问 Binance Spot SBE 市场数据的权限；此录制器不需要交易权限。缺失或不完整的凭据会使 `run` 在节点启动前失败，而不是悄悄选择 JSON 传输。

`BINANCE_SBE_CREDENTIALS_FILE` 会覆盖默认的 `env/binance-spot-sbe.toml`。该文件只能包含 `api_key` 和 `private_key`，并且不能被组用户或其他所有用户读取。`private_key` 是本地 Ed25519 签名密钥，而不是 Binance 的 HMAC Secret Key。它会被作为数据解析，绝不会作为 shell 脚本执行。旧版的 `api_secret` 字段会被拒绝。

对于 Predict + Binance 录制器，请创建这两个被忽略的文件：

```bash
mkdir -p env
cp examples/predictfun.credentials.toml.example env/predictfun.toml
cp examples/binance-spot-sbe.credentials.toml.example env/binance-spot-sbe.toml
chmod 600 env/predictfun.toml env/binance-spot-sbe.toml
```

在 `env/predictfun.toml` 中设置 `api_key`。在 `env/binance-spot-sbe.toml` 中设置 Binance API key 及对应的 Ed25519 `private_key`：

```toml
api_key = "the-api-key-id-returned-by-binance"
private_key = """<complete local Ed25519 private key in PKCS#8 PEM format>"""
```

粘贴本地密钥时，请保留 PEM 头、尾以及其中的换行符。

私钥在内部会被映射到 NautilusTrader 通用的 `BinanceDataClientConfig.api_secret` 字段，因为该上游字段在 Binance 的两种认证模式下都承载签名凭据。面向用户的 SBE 文件有意将其称为 `private_key`；不接受 `api_secret`。

构建包含所需两个适配器的单一产品 CLI，然后校验并运行标准的 5m/15m 配置。凭据路径通过显式方式传入；它们的值不会被放入录制配置或 shell 历史中。

```bash
./scripts/cargo.sh +1.99.1 build --release -p catalog-capture-cli \
  --no-default-features --features venue-binance,venue-predict

PREDICT_CREDENTIALS_FILE="$PWD/env/predictfun.toml" \
BINANCE_SBE_CREDENTIALS_FILE="$PWD/env/binance-spot-sbe.toml" \
  ./target/release/catalog-capture-cli validate \
  --config examples/capture.predict-crypto-updown.toml

PREDICT_CREDENTIALS_FILE="$PWD/env/predictfun.toml" \
BINANCE_SBE_CREDENTIALS_FILE="$PWD/env/binance-spot-sbe.toml" \
  ./target/release/catalog-capture-cli run \
  --config examples/capture.predict-crypto-updown.toml
```
