# Wren Context

[文档中心](docs/README.md) · [首次使用](docs/user/QUICK_START.md) · [运维](docs/deployment/OPERATIONS.md) · [接口](docs/api/API_REFERENCE.md) · [开发](docs/development/DEVELOPMENT.md) · [变更](CHANGELOG.md)

从数据连接到可复核回答的自托管工作台。业务用户可以先看可用主题、选择问题、核对口径，再查看结果与依据。数据管理员维护连接、模型、关系和权限。无推理模型时先验证连接、建模和手工 SQL。

**当前基线**　WrenAI Python 0.18.0、wren-core-py 0.8.2、Next.js 15.5.29。前端复用了 Classic 组件。标准拓扑为一个 Linux 容器、一个 API 进程和一个 Web 进程。无需额外启动 Classic、Qdrant 或旧版 Ibis 服务。模型端点、业务数据库、可选样例和运行数据独立管理。

## Docker 部署，快速使用

适用于已安装 Git、Bash、Python 3.10+、Docker Engine 和 Compose v2 的 Linux x86_64 主机。用有本机 Docker 权限的用户（UID 1000 或 root）执行。公开仓库可直接通过 HTTPS 克隆，无需配置 SSH 密钥。

```bash
git clone https://github.com/baopin/wren-context.git
cd wren-context
bash scripts/ops.sh docker
```

默认只启动一个名为 `wren-context-1` 的应用容器，**无需手动配置 `.env`**。首次启动优先复用本机的 `wren-context:local`，没有该镜像时从当前源码构建，需联网下载依赖。只使用来源可信、版本匹配的镜像。重复执行会保留本实例的配置和数据，不会自动升级。

### 用账号登录

1. 看到 `ready: web, API, storage` 后，在部署机的私人终端执行以下命令。首次账号和随机密码仅保存在部署机，请勿截图、转发或提交。

   `bash scripts/ops.sh credentials`

2. 在同一局域网的电脑上打开终端 `Open` 后的完整网址（默认 `http://服务器私网IP:3018/`），输入显示的账号和密码。登录后修改密码并妥善保存，后续使用自己的账号和新密码。
3. 在新项目导入[三行订单练习](docs/user/QUICK_START.md)，核对合计 290。无需外部模型即可练习 SQL。自然语言问答需要另行[配置模型](docs/user/USER_GUIDE.md#model-configuration)。

**访问范围**　首次部署会从默认网卡识别服务器私网 IPv4，只允许同一 /24 网段访问。HTTP 未加密，请仅在可信内网使用。无需远程访问时，首次启动改用 `WREN_LAN_HOST='' bash scripts/ops.sh docker`。

如果看到 `Local only`，说明没有启用私网入口。已有配置会保留。请按[部署参数](docs/deployment/DEPLOYMENT.md#部署参数)指定网卡或调整端口，运行 `bash scripts/ops.sh docker` 后使用新输出的网址。

|目标|从这里开始|
|---|---|
|首次使用与理解结果|[用户指南](docs/user/USER_GUIDE.md) · [五套可选样例](docs/deployment/DEPLOYMENT.md#sample-data)|
|弄清需求和当前缺口|[功能范围](docs/product/IMPLEMENTATION-STATUS.md#requirements) · [全局 PRD](docs/product/PRD.md) · [实施状态](docs/product/IMPLEMENTATION-STATUS.md)|
|部署、升级、故障恢复|[安装部署](docs/deployment/DEPLOYMENT.md) · [迁移与回退](docs/deployment/UPGRADE.md#migration-debian) · [脚本索引](docs/deployment/OPERATIONS.md#scripts)|
|接手研发|[架构设计](docs/development/ARCHITECTURE.md) · [贡献和版本管理](CONTRIBUTING.md) · [UI 规范](docs/development/DEVELOPMENT.md#ui-style)|
|验证和发布|[验收方法](docs/testing/ACCEPTANCE.md) · [49 项模板](docs/testing/acceptance.csv) · [历史验证](docs/testing/evidence.csv) · [变更日志](CHANGELOG.md)|
|控制信息披露|[安全边界](SECURITY.md) · [来源与许可](docs/THIRD-PARTY.md) · [许可证](LICENSE)|

![导入三行合成订单后的首页，可查看字段、推荐问题和 SQL 编辑器](docs/images/home.png)

浏览器 → 一个应用容器（Next.js → FastAPI → Wren Python）→ 已授权的数据库与模型服务。数据目录独立持久化，部署图见[架构](docs/development/ARCHITECTURE.md)。

## 在空白 Linux 主机上试用

先安装 Git、Bash、iproute2、Python 3.10+、Docker Engine 与 Compose v2 插件。脚本不会安装系统组件。用同一账户检查本机 Docker、空闲端口 3018 和 8018，以及基础镜像和依赖源的访问权限。

```bash
git --version
python3 --version
docker version
docker compose version
docker context show
```

确认 Docker 服务可用后，按上面的 [Docker 快速部署](#docker-部署快速使用) 克隆、启动并登录。已解压源码的用户直接在源码根目录执行 `bash scripts/ops.sh docker`。想分步检查的新用户也可以在克隆后用以下命令代替一键启动。

```bash
bash scripts/ops.sh init
bash scripts/ops.sh preflight
bash scripts/ops.sh install
bash scripts/ops.sh status
```

分步安装时，已导入本地镜像请将 `install` 换成 [`install --offline`](docs/deployment/DEPLOYMENT.md#offline-install)。已有数据或独立容器请先看[迁移流程](docs/deployment/UPGRADE.md#migration-debian)。健康检查不覆盖外部模型和数据库权限。仓库不含业务数据、模型密钥或可选样例包。

## 日常管理

```bash
bash scripts/ops.sh stop
bash scripts/ops.sh backup
bash scripts/ops.sh start
bash scripts/ops.sh restart
```

备份含敏感内容，移入加密的独立存储。Git 仅保存可构建源码与脱敏文档。应用有对应源码下载入口，仓库即使私有也不能将内部材料混入发布包。当前候选的验证范围与未完成事项见[实施状态](docs/product/IMPLEMENTATION-STATUS.md)。
