# Wren Context

**面向业务团队的自托管数据分析工作台。** 连接数据库或上传 CSV，从首页推荐的问题开始，使用自然语言或 SQL 查询数据，再用结果表、图表和原始 SQL 核对答案。

[快速部署](#docker-部署快速使用) · [第一次分析](#第一次分析) · [系统架构](#系统架构) · [使用指南](docs/user/USER_GUIDE.md) · [完整文档](docs/README.md) · [更新日志](CHANGELOG.md)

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

## Docker 部署，快速使用

适用于已安装 Git、Bash、Python 3.10+、iproute2、Docker Engine 和 Compose v2 的 Linux x86_64 主机。使用有本机 Docker 权限的 UID 1000 用户或 root。新机器请先看[在空白 Linux 主机上试用](#在空白-linux-主机上试用)。

### 1. 在服务器启动

```bash
git clone https://github.com/baopin/wren-context.git
cd wren-context
bash scripts/ops.sh docker
```

脚本自动创建本地配置，默认启动一个容器 `wren-context-1`，首次使用无需编辑 `.env`。如果本机已有可信且版本匹配的 `wren-context:local`，脚本会直接复用。否则从源码构建，首次构建需要联网下载依赖。

### 2. 获取首次登录凭据

看到 `ready: web, API, storage` 后，在服务器的私人终端执行以下命令。

```bash
bash scripts/ops.sh credentials
```

### 3. 在浏览器登录

在同一局域网的电脑上打开终端 **`Open` 后的完整网址**，输入上一步显示的账号和密码，首次登录后修改密码。已有实例继续使用原账号。忘记网址时，运行 `bash scripts/ops.sh status`。

> [!IMPORTANT]
> 默认使用服务器私网 IPv4 和端口 `3018`，已有实例沿用原配置。局域网入口使用 HTTP，默认仅允许同一 `/24` 网段访问，请仅在可信内网使用。若显示 `Local only`，请按[部署参数](docs/deployment/DEPLOYMENT.md#部署参数)指定网卡。仅需本机访问时，首次启动可用 `WREN_LAN_HOST='' bash scripts/ops.sh docker`。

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

Wren Context 采用单机、单应用容器部署。浏览器通过同一入口访问页面和 API。应用容器内同时运行 Next.js 和 FastAPI，查询任务由独立工作进程执行。

```mermaid
flowchart TD
    browser["浏览器 · API 客户端 · MCP 客户端"] --> web
    subgraph app["wren-context-1 · 应用容器"]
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
| [持久化存储](docs/development/ARCHITECTURE.md#存储与恢复单元) | 账号、项目、连接信息和运行结果保存在容器外的独立目录。每个实例独占一份数据目录。 |

查看[完整架构设计](docs/development/ARCHITECTURE.md)，了解请求流程、存储位置及部署限制。产品目标与当前验证范围分别见[需求文档](docs/product/PRD.md)和[实施状态](docs/product/IMPLEMENTATION-STATUS.md)。

## 在空白 Linux 主机上试用

先安装 Git、Bash、Python 3.10+、iproute2、Docker Engine 及 Compose v2 插件。应用脚本不会安装这些系统组件。用计划部署的账号检查环境。

```bash
git --version
python3 --version
ip -4 route show default
docker version
docker compose version
docker context show
```

确认 Docker 服务可用、上下文指向本机，默认端口 `3018` 和 `8018` 空闲，再按[快速部署](#docker-部署快速使用)执行。无法访问依赖源时请使用[离线安装](docs/deployment/DEPLOYMENT.md#offline-install)。已有数据的服务器请先阅读[迁移与回退](docs/deployment/UPGRADE.md#migration-debian)。

## 日常运维

在仓库根目录按需选择命令。

| 操作 | 命令 |
| --- | --- |
| 查看状态和访问地址 | `bash scripts/ops.sh status` |
| 启动已有实例 | `bash scripts/ops.sh start` |
| 停止服务 | `bash scripts/ops.sh stop` |
| 重启服务 | `bash scripts/ops.sh restart` |
| 查看近期日志 | `bash scripts/ops.sh logs` |
| 停机后备份 | `bash scripts/ops.sh backup` |

拉取新代码或重启容器不会自动更新已有镜像。升级前请备份并按[升级指南](docs/deployment/UPGRADE.md)构建、验证和切换新版本。备份可能包含连接凭据和查询结果，请加密保管。

## 开发与贡献

- [开发环境](docs/development/DEVELOPMENT.md) · [引擎升级](docs/development/ENGINE_UPGRADE.md) · [测试与验收](docs/testing/ACCEPTANCE.md)
- [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [运维与排障](docs/deployment/OPERATIONS.md)

## 许可证与致谢

Wren Context 采用 [AGPL-3.0](LICENSE)，复用了 [WrenAI](https://github.com/Canner/WrenAI) 的部分 Classic 界面组件和查询引擎。引擎源码保留其 [Apache-2.0 许可证](vendor/LICENSE-WREN)。详见[第三方代码与依赖清单](docs/THIRD-PARTY.md)。
