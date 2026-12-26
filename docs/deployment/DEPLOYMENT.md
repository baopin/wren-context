# 安装、配置和运维

相关章节　[实例配置](#configuration) · [离线安装](#offline-install) · [示例数据集](#sample-data)

## 镜像与运行环境

Dockerfile 分阶段安装依赖、编译前端和组装运行镜像。最终镜像保留 Python、Node、数据库驱动、自定义 Web 入口和对应源码包。编译器、npm、前端构建缓存和未使用的前端包留在构建阶段。构建缓存和历史镜像仍可能占用宿主机磁盘。

升级现有实例时请按[升级指南](UPGRADE.md)构建新标签并保留旧标签。直接重复执行 docker 命令会复用已有镜像。比较相同平台的镜像大小可使用 `docker image inspect --format '{{.Size}}' 镜像标签`，结果以字节计，不代表网络传输大小。升级 Next.js 或数据库驱动后，重新核验页面路由、静态资源、查询与对应源码下载。

## 选择安装路径

|场景|做法|通过条件|
|---|---|---|
|首次部署至新 Linux 主机|克隆后运行 `bash scripts/ops.sh docker`|新数据路径、健康就绪、首次登录、最小查询|
|已有数据或独立容器|先按[迁移文档](UPGRADE.md#migration-debian)做副本验证|不占用原路径或端口，能退回旧版|
|联网受限|在可构建的同架构环境制作并验收镜像，离线导入|镜像和源码版本一致，摘要核对通过|
|本地研发|独立 Linux 账户与专用工作目录，按文末原生流程|自行负责依赖、日志、启停和隔离|

## 首次部署

以 Linux x86_64、Docker Engine 和 Compose v2 为目标，使用本机 Docker 上下文、主机网络和 Linux 权限。主机包含 Git、Bash、iproute2、Python 3.10+、可用的 Docker 权限。Compose 需支持 `config --format json`、`up --wait` 和 `--pull never`。不在共享主机上挂载 Docker 套接字给应用。Docker Desktop、远端 Docker 上下文和多副本未验证。

```bash
git --version
docker version
docker compose version
docker context show
df -h /srv
git clone https://github.com/baopin/wren-context.git
cd wren-context
git rev-parse HEAD
bash scripts/ops.sh docker
bash scripts/ops.sh credentials
```

使用 HTTPS 克隆公开仓库，无须 GitHub 登录或 SSH 密钥。首次试用可用 main，正式切换先检出审核过的提交。默认不需要编辑 .env。首次启动自动创建本地配置，已有配置保持原样。只在私人终端运行 credentials，使用显示的本地账号和密码登录，修改密码后首次凭据失效。账号与 GitHub 账号相互独立。

### 部署参数

首次运行可在 docker 命令前指定下表中的项目名、镜像名、状态根、端口和局域网地址，这些参数会保存到新建的 .env。自定义部署也可用 `bash scripts/ops.sh init` 先生成配置再调整。不要把同一组目录、端口或 Compose 项目名用于多个实例。Shell 中同名变量可能覆盖 .env，用受控终端核对。项目名是 Compose 识别实例的依据，和镜像标签、目录、端口一起隔离。镜像标签示例为 `wren-context:release-001`。不要用同一标签覆盖回退镜像。

|参数|默认值|含义|
|---|---|---|
|COMPOSE_PROJECT_NAME、WREN_IMAGE|wren-context、wren-context:local|容器名为项目名加 `-1`，默认 `wren-context-1`。多个实例分别命名|
|WREN_STATE_ROOT|root 使用 /srv/wren-context，UID 1000 使用 $HOME/.wren-context|仅限独立绝对路径，父目录需存在；不在源码树内|
|WREN_WEB_PORT、WREN_API_PORT|3018、8018|本机 Web 和内部 API。API 只绑定回环地址，须独立占用空闲端口|
|WREN_LAN_HOST、WREN_LAN_PORT|自动识别、3018|首次初始化从默认路由网卡选择唯一私网 IPv4。未单独指定局域网端口时沿用 Web 端口，两个监听地址不同|
|WREN_LAN_CLIENT|空|默认同一 /24；填写可缩小到该网段一个客户端|
|WREN_MCP_PUBLIC_ORIGIN|空|MCP 默认为回环来源。外部接入需单独部署并验证 HTTPS 来源，参见 [MCP 指南](../api/MCP.md)|
|WREN_POSTGRES_HOSTS、WREN_MYSQL_HOSTS|空|部署前按实际设置逗号分隔目标白名单，空值不代表拒绝所有连接|
|WREN_FIRST_VALUE、WREN_REVIEW_LAB|空、0|按内部项目 ID 控制试点，实验能力还需单独授权。不要直接设置通配符|

一键启动优先复用配置指定的本机镜像，缺少时才构建。需要指定已有镜像时，核对版本和摘要后，在全新检出中运行 `WREN_IMAGE=wren-context:release-001 bash scripts/ops.sh docker`，将标签替换为实际名称。启动已有实例会核对检出目录、挂载和镜像。没有对应容器但状态目录非空时会停止，请先核对实例再运行 check 和 up。

### 分步安装（可选）

已一键启动的实例跳过本节。在空白主机先运行 `bash scripts/ops.sh init`。首次联网安装运行 `bash scripts/ops.sh install`，会先检查目录、容器、标签与监听端口，再构建镜像、创建目录并启动。离线安装参见[离线指南](#offline-install)。若初次安装中断，先检查镜像和目录，切勿删除数据重试。以下是手动分步执行的替代流程，无需在 install 后重复运行。

```bash
bash scripts/ops.sh preflight
bash scripts/ops.sh prepare
bash scripts/ops.sh check
bash scripts/ops.sh build
bash scripts/ops.sh up
bash scripts/ops.sh status
```

prepare 只对空目录执行一次，以 UID 1000 或 root 创建状态根、data、sample-data、backups，权限 0700。自定义状态根的父目录需存在且可写。不要递归调整已有业务目录权限。构建需要 Docker Hub 上的 Node 22.23.5、Python 3.12.16 镜像，以及 Debian、PyPI、npm 软件源。锁文件约束应用依赖，基础镜像与系统软件包仍需发布时记录摘要。

运行 `bash scripts/ops.sh status` 查看实际访问地址。用同网段电脑打开 `Open` 后的网址，在服务器私人终端运行 `bash scripts/ops.sh credentials` 查看首次凭据。首次登录后修改密码。确认浏览器能打开首页和 /api/health，再核对项目与账号。使用 HTTP，须由可信网络边界保护。公网访问、反向代理或 TLS 终止须另行设计并验证 Host、Origin、Cookie 与 OAuth 地址。

## 验收和日常管理

- `status` 应返回 ready。登录后新建隔离项目，导入一份有权使用的 [样例](#sample-data) 或 CSV，核对行数与汇总。模型调用单独授权和测试，不以登录页替代。
- `bash scripts/ops.sh stop`、`start`、`restart` 仅针对当前 Compose 项目。restart 是先停再 up。改配置先 check，更新代码先 build，再 up。默认 restart 策略为 no，主机重启后手动 start。需要自启动时另行评估并演练。
- `bash scripts/ops.sh logs` 查看容器最近输出。子进程日志在状态目录的 data/logs/api.log、web.log。只在本机诊断，外发前脱敏。正常停机后 services.json 应移除。
- `bash scripts/ops.sh backup` 在停止后运行，含凭据与结果。恢复、迁移、回退参见[恢复演练](UPGRADE.md#migration-debian)。

故障定位见[运维排障](OPERATIONS.md#troubleshooting)。

## 原生开发补充

安装 Python 3.12、Node.js 22 与 npm、编译工具、pkg-config、MySQL 开发库、unixODBC 和所需驱动，平台包名参照 Dockerfile。sh 脚本需可执行。以下命令只在独立开发目录运行，始终保持同一组端口与数据变量。

```bash
bash scripts/install.sh
export WREN_UI_DATA="$PWD/data"
./scripts/python scripts/demo.py
./scripts/python scripts/smoke.py
./scripts/python scripts/manage.py start
./scripts/python scripts/health.py
./scripts/python scripts/manage.py stop
```

demo 只在空白测试环境创建一次。原生启动不读取 Compose 的 .env。不要用原生 stop 管理容器写出的 PID。

<a id="configuration"></a>

## 实例配置

所有命令从仓库根执行。默认部署无需编辑 .env。仅自定义实例需要核对[部署参数表](#部署参数)和[配置模板](../../.env.example)。不要提交 .env。主机上的同名环境变量优先，切换实例时使用干净终端。下面只列需要改的行。

### 三种用法

**仅限同机试用。** 首次启动用 `WREN_LAN_HOST='' bash scripts/ops.sh docker`，已有实例将 .env 中的 WREN_LAN_HOST、WREN_LAN_CLIENT 留空。重启后仅本机可访问。使用 UID 1000 或 root 操作本机 Docker。若 /srv 不可写，可在源码树之外选择当前用户有权限的新目录。父目录需存在，状态根不可是链接。已有空根目录应为 UID 1000、0700。

**通过其他电脑访问。** 首次执行 docker 或 init 会检测默认网卡。如果没有唯一可用的私网地址，或已显式留空，脚本显示 Local only。首次启动可直接指定 `WREN_LAN_HOST=服务器私网IP bash scripts/ops.sh docker`，请替换为服务器实际地址。已有 .env 不会自动改写，需要修改时调整其中的下列参数后运行 `bash scripts/ops.sh docker`。先用 `ip addr` 核对本机网卡。将下方占位符连同尖括号替换为实际私网 IPv4。客户端需与服务端处于同一个 /24。客户端留空时同网段均可访问。明文 HTTP 只限可信隔离网络，不在此传输生产密钥。

```dotenv
WREN_LAN_HOST=<服务器私网IPv4>
WREN_LAN_PORT=3018
WREN_LAN_CLIENT=<客户端私网IPv4>
```

在允许的客户端用服务端实际 IP 和 LAN 端口打开根路径。不要使用客户端自己的 localhost。远程 MCP 需另外满足[来源与授权](../api/MCP.md)。

**第二套独立实例。** 独立检出目录、独立 .env。以下同时更换项目名、镜像标签、状态路径与端口。复制的运行数据需要另行隔离出站。

```dotenv
COMPOSE_PROJECT_NAME=wren-sandbox
WREN_IMAGE=wren-context:sandbox-001
WREN_STATE_ROOT=/srv/wren-sandbox
WREN_WEB_PORT=13001
WREN_API_PORT=8019
WREN_LAN_PORT=13019
WREN_FIRST_VALUE=
WREN_REVIEW_LAB=0
```

### 哪些设置会生效

|来源|使用方式|验证|
|---|---|---|
|Compose .env|只传入 compose.yaml 明确映射的设置，应用镜像和实例名由 Compose 处理|运行 docker compose --env-file .env -f compose.yaml config -q。已有实例改参数前先备份，check 后用 up 重新应用|
|运行数据|容器使用状态根下的 data。样例只读映射到 /app/sample-data|恢复后核对权限与托管路径，检查样例卡片|
|后台配置|默认推理、备用、Embedding、访问授权和执行预算分别管理|模型保存后测试，按用户角色核对实际请求|
|原生进程|WREN_UI_DATA、WREN_UI_SAMPLE_DIRECTORY、WREN_POSTGRES_SOCKET_DIRS 等由启动环境传入|原生启动不读 Compose 文件。首次可用 WREN_UI_ADMIN_PASSWORD 的原生部署须由安全注入提供，不写进仓库|

项目试点标识取内部 ID，样例试点格式为 `sample:<内部ID>`，与界面五位编号不同。WREN_REVIEW_LAB=1 还需要满足相关功能的单独判断。真实库不要照搬测试开关。回环端口默认值、主机目录和 LAN 入口不得与另一个实例混用。

<a id="offline-install"></a>

## 离线安装

适用条件是目标服务器不能访问软件源，但已经具备 Docker Engine、Compose v2、Bash、Python 3.10+ 和匹配架构的**已验证应用镜像**。普通源码 ZIP 不包含 Docker 镜像。没有可信镜像时不能完成离线部署。

### 在获准联网的构建机

在干净检出、空状态目录和独立标签下按[安装部署](DEPLOYMENT.md)完成构建与验收。下例目录须专用且位于仓库外，标签与 .env 的 WREN_IMAGE 一致。只有创建过 Git 提交后才执行 git archive。

```bash
set -eu
umask 077
OUT="$HOME/wren-offline-$(date +%Y%m%d-%H%M%S)"
mkdir "$OUT"
TAG=$(docker compose --env-file .env -f compose.yaml config --images)
git rev-parse HEAD > "$OUT/commit.txt"
git archive --format=tar.gz -o "$OUT/source.tar.gz" HEAD
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$TAG" > "$OUT/image-id.txt"
printf '%s\n' "$TAG" > "$OUT/tag.txt"
docker image save -o "$OUT/image.tar" "$TAG"
(cd "$OUT" && sha256sum source.tar.gz image.tar commit.txt image-id.txt tag.txt > SHA256SUMS)
```

通过授权渠道移交目录，独立确认提交、镜像 ID 与校验文件来源。另行准备必要的样例授权和外部数据库凭据。不要将运行数据打入镜像。不要复用含客户文件的调试镜像。

### 在目标主机

在交付目录中执行，仅加载来源可信且摘要一致的制品。先确认同名标签不会覆盖本机其他镜像。

```bash
set -eu
sha256sum -c SHA256SUMS
TAG=$(cat tag.txt)
if docker image inspect "$TAG" >/dev/null 2>&1; then echo '标签已存在，请先核对'; exit 1; fi
docker image load -i image.tar
test "$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$TAG")" = "$(cat image-id.txt)"
mkdir checkout
tar -xzf source.tar.gz -C checkout
cd checkout
bash scripts/ops.sh init
```

编辑 .env，令 WREN_IMAGE 等于 tag.txt 中的值，分配新状态目录、项目名与端口。确认本机架构匹配后执行：

```bash
bash scripts/ops.sh install --offline
bash scripts/ops.sh status
```

安装前脚本会在断网临时容器内检查管理入口、健康检查和备份脚本。提示 Incompatible offline image 时，停止使用该镜像，核对制品版本。不要给旧镜像改标签冒充新版本。检查通过后仍需执行[首次使用](../user/QUICK_START.md)。镜像可离线运行，不保证远端推理模型或数据库可访问。若要保留原有用户和项目，改走[备份恢复](UPGRADE.md#backup-restore)。

<a id="sample-data"></a>

## 示例数据集

在未设置连接的项目中打开「设置 → 数据连接 → 继续设置 → 试用 sample data」。选择一个数据集，确认后导入项目独立的 DuckDB 并发布模型和关系。已配置的项目只展示当前选择。验收请使用新项目，重置会清除原有内容。

[Wren AI 示例说明](https://docs.getwren.ai/cp/getting_started/sample_data)

|数据集|来源|模型与口径|
|---|---|---|
|电子商务|[Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)|沿用已有 9 个 Parquet 文件，99,441 笔订单。邮编前缀与地理位置为多对多。|
|卡交易|[Transactions Fraud](https://www.kaggle.com/datasets/computingvictor/transactions-fraud-datasets/data)|5 个模型，13,305,915 笔交易。8,914,963 个训练标签，未标记交易不能视作正常。关联标签时使用左连接保留所有交易。金额为美元小数，邮编为文本。排除卡号、CVV、用户地址与经纬度。|
|酒店评分|[International Hotel Booking Analytics](https://www.kaggle.com/datasets/alperenmyung/international-hotel-booking-analytics/data?select=hotels.csv)|3 个模型，50,000 条评价关联 25 家酒店与 2,000 个用户。|
|人力资源|[MySQL Employees](https://dev.mysql.com/doc/employee/en/employees-installation.html) · [原始文件](https://github.com/datacharmer/test_db)|6 个模型，300,024 名员工，2,844,047 条历史薪资。统计在职数据时按时间区间过滤。|
|供应链|[Supply Chain Analysis](https://www.kaggle.com/datasets/harshsingh2209/supply-chain-analysis)|将原始 100 个 SKU 拆分为销售、产品、运输、生产、客户群体、供应商 6 个模型。按客户群体以及供应商名称与地点分配关联编号。联表后校验行数和销售额。|

### 离线安装与验收

源码包不含原始数据和样例文件。恢复时将备份的 sample-data 目录挂载到 /app/sample-data（只读），或设置 WREN_UI_SAMPLE_DIRECTORY。仅在文件齐全时启用对应卡片。项目每次导入持有独立副本，须预留相应磁盘空间。遵循上游数据使用条款。

重建时保留根目录的 Olist 文件（文件名见 server/data_setup.py 的 SAMPLE_MODELS）。将卡交易、酒店和供应链的原始 ZIP 依次保存为 inputs/card.zip、inputs/hotel-full.zip、inputs/supply.zip。将 MySQL test_db 的 load_NAME.dump 按 NAME 命名放入 inputs/hr/，包括 employees、departments、dept_emp、dept_manager、titles、salaries1、salaries2、salaries3。使用项目的 DuckDB 环境执行以下命令，确保 /tmp 有足够空间。先构建到空目录，通过验收后再部署。

```sh
./scripts/python scripts/prepare_samples.py inputs prepared credit-card hotel-reviews human-resources supply-chain
# 把 prepared 的四个子目录与 Olist 文件放到同一个 sample-data 目录后执行
WREN_UI_SAMPLE_DIRECTORY="$PWD/sample-data" REQUIRE_SAMPLE_PACKS=1 ./scripts/python -m pytest -q -s tests/test_samples.py
```

测试在隔离目录登录、创建项目、导入、检查模型和关系、执行联表查询，并验证重复提交及无效数据集不会覆盖项目。

### 电子商务文件检查

Olist 的九个 Parquet 文件直接放在 sample-data 根层。下列 Bash 检查只确认文件存在且非空，在已准备样例的目录上层执行。下载的 CSV 不能通过改后缀替代 Parquet，需另行验证字段、类型、主键及来源授权。

```bash
for table in customers order_items orders order_payments products order_reviews geolocation sellers; do
  f="sample-data/olist_${table}_dataset.parquet"
  test -s "$f" || echo "缺少 $f"
done
test -s sample-data/product_category_name_translation.parquet || echo '缺少品类翻译表'
```

目录结构如下。开始前在样例、项目存储和临时空间所在的文件系统分别运行 `df -h`，用 `du -sh sample-data` 取得实际体积。按输入文件、解压中间文件、每项目独立导入副本和升级快照估算峰值，实际容量须以目标数据演练为准。

```text
sample-data/
├── olist_*_dataset.parquet  （8 个，上述循环列出全部文件名）
├── product_category_name_translation.parquet
├── credit-card/
├── hotel-reviews/
├── human-resources/
└── supply-chain/
```

四个子目录名与 prepare_samples.py 的数据集标识一致。没有样例原件时改用[三行订单练习](../user/QUICK_START.md)，这只能验证 CSV 链路。
