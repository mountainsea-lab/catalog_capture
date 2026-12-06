# Docker 本地构建与运行验证

本文档与 `deploy/README.md` 中的原生进程及 launchd/systemd 服务说明分开，专用于手动构建和验收 Docker 部署。命令请从仓库根目录执行；Compose 文件和 Dockerfile 位于仓库根目录。

## 适用范围

- macOS：使用 Docker Desktop、OrbStack 等 Linux 容器运行时。
- Linux：Docker Engine 与 Docker Compose v2。
- 在当前 Docker 主机架构上本机构建 ARM64 或 x86_64 镜像。不包含跨架构构建。
- Dockerfile 在临时 builder 阶段按 CI 固定版本克隆 Nautilus 到项目同级路径 `/workspace/nautilus_trader_quantity_commission`，与 Cargo path dependency 布局一致。宿主机的 sibling checkout 不会自动进入 build context。

首次构建需要下载 Rust/Cargo 依赖并编译 Nautilus 与 CLI。首次构建可能耗时较长；不要在短时间内重复启动多个 build。下文的等待时间只是参考，若命令仍在编译且没有报错，等待它完成即可。

## 1. 检查 Docker 与 Compose

```bash
docker version
docker compose version
```

确保 Docker daemon 正在运行，并确认 Docker 当前使用的是预期架构：

```bash
docker info --format '{{.OSType}}/{{.Architecture}}'
```

## 2. 构建镜像

在仓库根目录运行：

```bash
docker build --progress=plain -t catalog-capture:local .
```

首次构建可能需要较长时间，尤其是依赖克隆和 Rust release 编译阶段。成功时命令以退出码 `0` 结束并生成 `catalog-capture:local`。查看镜像架构：

```bash
docker image inspect catalog-capture:local --format '{{.Os}}/{{.Architecture}}'
```

也可以用 Compose 构建：

```bash
docker compose build capture
```

如需裁剪编译进镜像的 venue adapters，可在 build 时设置 `CAPTURE_FEATURES`，例如：

```bash
CAPTURE_FEATURES=venue-deribit docker compose build capture
```

配置文件只能启用已编译进镜像的 adapter。修改 features 后应重新构建镜像。

## 3. 检查 CLI 并校验配置

```bash
docker run --rm catalog-capture:local --help
docker run --rm \
  -v "$PWD/examples/docker/capture.toml.example:/config/capture.toml:ro" \
  catalog-capture:local \
  validate --config /config/capture.toml
```

配置校验通过后，再启动长期采集。

## 4. Compose 启动与观察

默认使用示例配置，数据写入仓库下 `data/docker-capture`。先查看 Compose 展开结果：

```bash
docker compose config
```

启动服务：

```bash
docker compose up -d --build
```

查看状态和日志：

```bash
docker compose ps
docker compose logs -f capture
```

按需指定自己的配置、数据目录和环境变量文件：

```bash
CAPTURE_CONFIG=./path/to/capture.toml \
CAPTURE_DATA_DIR=./data/my-capture \
CAPTURE_ENV_FILE=./.env.docker \
  docker compose up -d --build
```

Compose 将配置以只读方式挂载为 `/config/capture.toml`，数据目录挂载到 `/data`。示例配置将 catalog 写入 `file:///data/catalog`。可选环境变量文件不在镜像构建阶段使用；不要把密钥写入 Dockerfile 或提交到版本库。

## 5. 停止与持久化检查

优雅停止服务：

```bash
docker compose stop capture
```

Compose 向容器发送 SIGTERM，并最多等待 2 分钟让采集器完成正常停止和数据落盘。检查容器日志没有异常后，可移除容器和网络：

```bash
docker compose down
```

`docker compose down` 不会删除 bind-mounted 主机数据目录。检查数据仍然存在：

```bash
find ./data/docker-capture -maxdepth 4 -type f -print
```

**不要**使用 `docker compose down -v` 作为日常清理命令，也不要删除 `data/docker-capture`，除非确认其中的采集数据不再需要。

## 6. 手动验收清单

- [ ] `docker build` 退出码为 `0`，生成 `catalog-capture:local`。
- [ ] 镜像报告的架构与当前 Docker 主机架构一致。
- [ ] 容器内 `--help` 正常输出。
- [ ] 示例配置在镜像内通过 `validate`。
- [ ] `docker compose up` 后服务运行，日志显示正常启动。
- [ ] 停止后主机挂载目录中仍可见采集数据。
- [ ] `docker compose down` 后数据仍保留。

运行示例配置会连接 Binance USD-M Futures 公共行情，采集 ETHUSDT 永续合约的一分钟 bar，并持续运行，直到手动停止。首次运行前确认网络策略和数据目录位置符合预期。metrics 默认关闭且不发布端口。

## 常见问题

### 构建看起来停在 Rust 编译

大型 Rust release 首次构建需要编译整个依赖图。观察 Docker 输出中的 `Compiling ...` 行；只要仍有进展且没有错误，就继续等待。若构建工具或终端主动报告超时，重新运行同一条 build 命令以复用已完成的 BuildKit 层，再观察是否完成。

### Compose 找不到配置文件

上述命令要求从仓库根目录运行，因为 `compose.yaml` 中的 build context、配置和默认数据路径均相对仓库根目录。检查文件存在：

```bash
ls -l Dockerfile compose.yaml examples/docker/capture.toml.example
```

### Linux 主机上的数据目录权限

镜像进程以 UID/GID `10001` 非 root 运行。若 Linux bind mount 目录不可写，可为专用数据目录设置该 UID/GID 的所有权，例如：

```bash
sudo install -d -o 10001 -g 10001 ./data/docker-capture
```

仅对专用采集数据目录执行，不要将仓库或其他目录递归改为该所有者。
