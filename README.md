# Wren Context

**面向业务团队的自托管数据分析工作台。** 连接数据库或上传 CSV，从首页推荐的问题开始，使用自然语言或 SQL 查询数据，再用结果表、图表和原始 SQL 核对答案。

[Docker 部署](#docker-部署快速使用) · [物理机部署](#在空白-linux-主机上试用) · [第一次分析](#第一次分析) · [系统架构](#系统架构) · [使用指南](docs/user/USER_GUIDE.md) · [完整文档](docs/README.md) · [更新日志](CHANGELOG.md)

## 为什么用 Wren Context

假设你刚接手一张订单表，明天要解释各地区的销售差异。你可能还不知道有哪些字段，也不知道该先看订单量、销售额，还是平均每单金额。

| 你遇到的问题 | 在 Wren Context 中怎么做 |
| --- | --- |
| 接上数据后，不知道能问什么 | 打开「首页」，查看有权访问的模型、字段和关系。从「试着问问」选择有字段依据的问题。 |
| 同一个指标，不同同事算出的数字不同 | 在「建模」中确认每行代表订单还是明细，在「知识」中记录退款、去重和统计周期的规则，发布后用同一问题复核。 |
| 拿到一张图，想知道结论是否可靠 | 打开查询结果和 SQL，检查筛选条件、分组、分母及缺失值。保留筛选条件继续追问，把总额差异拆成订单量和单笔金额。 |
| 想让同事或应用复用同一套分析 | 按项目分配访问权限。团队成员可在浏览器中提问，应用可通过 [API](docs/api/API_REFERENCE.md) 或 [MCP](docs/api/MCP.md) 接入。 |

![导入示例订单后的项目首页，展示数据概览、可用字段、推荐问题和 SQL 编辑器](docs/images/home.png)

首页根据可见的数据结构推荐分析方向。某个地区是否真的异常，需要执行查询后结合样本量判断。

## 选择部署方式

两种方式都从本仓库的源码开始。**选一种即可。**

| 方式 | 适用场景 | 运行方式 |
| --- | --- | --- |
| [Docker 部署，快速使用](#docker-部署快速使用) | 已有 Docker，希望简化依赖管理 | 本机构建应用镜像，运行一个容器 |
| [在空白 Linux 主机上试用](#在空白-linux-主机上试用) | 不使用容器，需要直接管理进程和依赖 | 在宿主机安装 Python 和 Node.js，直接启动 API 与 Web |

## Docker 部署，快速使用

在 Linux x86_64 上安装 Git、Bash、Python 3.10+、iproute2、Docker Engine 及 Compose v2。使用可操作本机 Docker 的 UID 1000 用户或 root。首次构建需要访问基础镜像和软件源。

如果服务器需要代理，请先确认 Docker 守护进程能通过代理拉取基础镜像，并在当前终端导出 `HTTP_PROXY` 和 `HTTPS_PROXY`。脚本会把代理传给构建步骤。使用本机回环代理时，构建过程使用宿主机网络，请只构建可信源码。无需把代理写进项目的 `.env`。

**1. 克隆源码，在本机构建并启动**

```bash
git clone https://github.com/baopin/wren-context.git
cd wren-context
bash scripts/ops.sh docker
```

在干净主机上，脚本会自动生成 `.env`，用仓库的 Dockerfile 构建 `wren-context:local`，再启动容器 `wren-context-1`。无需手工编辑配置，也无需从镜像仓库拉取 Wren Context 成品镜像。

**2. 登录**

看到 `ready: web, API, storage` 后，在服务器的私人终端查看首次账号和随机密码。

```bash
bash scripts/ops.sh credentials
```

用同网段电脑打开终端 `Open` 后的完整网址，输入账号和密码，登录后修改密码。默认私网端口为 `3018`，已有实例沿用原配置。如果输出 `Local only`，请按[部署参数](docs/deployment/DEPLOYMENT.md#部署参数)指定服务器私网 IPv4。

**3. 管理容器**

| 操作 | 在源码目录执行 |
| --- | --- |
| 查看状态与访问地址 | `bash scripts/ops.sh status` |
| 启动或停止 | `bash scripts/ops.sh start` 或 `bash scripts/ops.sh stop` |
| 重启 | `bash scripts/ops.sh restart` |
| 查看日志 | `bash scripts/ops.sh logs` |
| 停机后备份 | `bash scripts/ops.sh backup` |

如果本机已有同名镜像，`docker` 命令会复用它。更新源码后请按[升级指南](docs/deployment/UPGRADE.md)构建新标签并验证，不要覆盖用于回退的镜像。

## 在空白 Linux 主机上试用

**物理机原生部署，不使用 Docker。** 以下以 Debian 系的 Linux x86_64 主机为例。系统依赖由管理员安装，后续用普通用户在同一个 Bash 终端内操作。

**1. 准备系统环境**

安装 Python 3.12（含 `venv` 和 pip）、Node.js 22 及 npm。若系统自带不同版本，请并行安装所需版本，保留系统 Python。再安装编译工具和数据库驱动。

```bash
sudo apt-get update
sudo apt-get install -y git ca-certificates build-essential pkg-config \
  default-libmysqlclient-dev unixodbc tdsodbc
python3.12 --version
node --version
npm --version
```

**2. 克隆源码并安装依赖**

```bash
git clone https://github.com/baopin/wren-context.git
cd wren-context
bash scripts/install.sh
```

安装脚本创建独立的 `.venv`，按锁文件安装 Python 和前端依赖，编译页面并校验源码包。

**3. 启动原生进程**

```bash
export WREN_UI_DATA="$HOME/.local/share/wren-context-native"
mkdir -p -m 700 "$WREN_UI_DATA"
export WREN_WEB_PORT=3018 WREN_API_PORT=8018
read -rp "服务器私网 IPv4（仅本机访问请回车）: " WREN_LAN_HOST
export WREN_LAN_HOST WREN_LAN_PORT=13018
./scripts/python scripts/manage.py start
./scripts/python scripts/health.py
```

**4. 登录和停止**

打开启动输出中 `Ready` 后的网址。指定私网地址后，其他电脑使用服务器私网 IP 和端口 `13018`。留空时只能在部署机本地访问。首次登录前，在私人终端查看本机生成的凭据。

```bash
cat "$WREN_UI_DATA/bootstrap-admin.json"
```

登录后修改密码。用 `./scripts/python scripts/manage.py status` 查看进程，结束试用时运行 `./scripts/python scripts/manage.py stop`。重新打开终端后，请先进入源码目录并恢复上面的环境变量。原生进程不读取 Compose 的 `.env`。

> [!IMPORTANT]
> 两种方式的局域网入口均使用 HTTP，默认限制在同一 `/24` 网段。请仅在可信内网使用，不要将凭据、数据目录或备份提交到仓库。多个实例必须分开配置端口和数据目录。

## 第一次分析

用仓库里的 [region_orders.csv](docs/examples/region_orders.csv) 试一遍。这个练习只需三笔订单，无需准备数据库、模型密钥或额外样例包。

1. 下载 CSV 原文件，保留文件名。在空项目的首页选择「继续设置」→「上传 CSV」→「继续」，选择文件并点击「导入 1 个文件」。
2. 返回首页，查看「数据概览」和「试着问问」。确认订单表包含 `order_id`、`region` 和 `amount`。
3. 在 SQL 编辑器中粘贴下面的查询，点击「运行 SQL」。

```sql
SELECT region,
       COUNT(*) AS orders,
       SUM(amount) AS total,
       AVG(amount) AS avg_order
FROM region_orders
GROUP BY region
ORDER BY region;
```

| 地区 | 订单数 | 总金额 | 平均每单金额 |
| --- | ---: | ---: | ---: |
| East | 2 | 90 | 45 |
| South | 1 | 200 | 200 |

**如何解读？** South 比 East 多 110，但 South 只有一笔订单。这个差额来自一笔大额订单，仅凭这三笔数据无法判断哪个地区长期表现更好。下一步可以补充订单日期，按完整月份比较订单量和平均每单金额。

**想用自然语言提问？** 管理员在「设置 → 智能体功能 → 模型」中[配置并测试推理模型](docs/user/USER_GUIDE.md#model-configuration)。返回首页，按顺序尝试这两个问题，核对回答与上表是否一致。

> 各地区有多少笔订单，合计和平均金额分别是多少？
>
> South 的总额更高，是因为订单更多吗？

[查看分步截图](docs/user/QUICK_START.md) · [连接自己的数据库](docs/user/USER_GUIDE.md#选择接入方式) · [准备可选样例数据](docs/deployment/DEPLOYMENT.md#sample-data)

## 系统架构

两种部署方式使用相同的请求流程。Docker 将 Web 和 API 放在一个容器中，原生部署由宿主机直接运行这两个进程。浏览器通过同一入口访问页面和 API，独立的工作进程执行查询。

```mermaid
flowchart TD
    browser["浏览器 · API 客户端 · MCP 客户端"] --> web
    subgraph app["Wren Context · 应用进程"]
        web["Next.js · 页面与请求转发"] --> api["FastAPI · 登录、权限与任务管理"]
        api --> worker["查询进程 · Wren Python / DuckDB"]
    end
    api --> state[("宿主机 · SQLite 与项目文件")]
    worker --> files["已导入的 CSV 与样例数据"]
    worker --> db[("已授权的业务数据库")]
    api -.-> models["按需配置的推理与嵌入服务"]
```

| 组件 | 职责与边界 |
| --- | --- |
| [Web 界面](web/server.cjs) | 展示推荐问题、模型关系、讨论和查询结果。自定义 Web 入口将 API 请求转发给本机后端。 |
| [应用后端](server/app.py) | 校验用户的项目权限，加载已发布的模型与知识，管理查询计划、审批和执行记录。 |
| [查询引擎](vendor/wren/__init__.py) | 结合数据模型处理查询，通过 DuckDB 或对应连接器访问数据。业务数据库由使用方独立管理。 |
| 推理与嵌入 | 自然语言问答需要推理模型。嵌入模型用于知识语义检索，可选配，无需单独部署向量数据库。接入外部服务前请核对数据发送范围。 |
| [持久化存储](docs/development/ARCHITECTURE.md#存储与恢复单元) | 账号、项目、连接信息和运行结果由宿主机的独立数据目录保存。每个实例独占一份数据目录。 |

查看[完整架构设计](docs/development/ARCHITECTURE.md)，了解请求流程、存储位置及部署限制。产品目标与当前验证范围分别见[需求文档](docs/product/PRD.md)和[实施状态](docs/product/IMPLEMENTATION-STATUS.md)。

## 开发与贡献

- [开发环境](docs/development/DEVELOPMENT.md) · [引擎升级](docs/development/ENGINE_UPGRADE.md) · [测试与验收](docs/testing/ACCEPTANCE.md)
- [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [运维与排障](docs/deployment/OPERATIONS.md)

## 许可证与致谢

Wren Context 采用 [AGPL-3.0](LICENSE)，复用了 [WrenAI](https://github.com/Canner/WrenAI) 的部分 Classic 界面组件和查询引擎。引擎源码保留其 [Apache-2.0 许可证](vendor/LICENSE-WREN)。详见[第三方代码与依赖清单](docs/THIRD-PARTY.md)。
