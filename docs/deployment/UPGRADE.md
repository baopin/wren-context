# 应用升级与回退

相关章节　[备份与恢复演练](#backup-restore) · [升级、离线迁移与回退](#migration-debian)

升级分三种情况。更换应用代码按本页操作，旧手工容器迁入 Compose 先看[迁移手册](#migration-debian)，变更 SDK 或原生核心还需通过[引擎兼容性验证](../development/ENGINE_UPGRADE.md)。

## 1. 留住原版本

在**原检出**保存以下结果到受控记录，工作树有修改时先查清归属。保留原 .env、镜像和数据，不让新旧实例同时操作一个目录。

```bash
git status --short
git rev-parse HEAD
TAG=$(docker compose --env-file .env -f compose.yaml config --images)
docker image inspect --format '{{.Id}}' "$TAG"
docker compose --env-file .env -f compose.yaml ps -a
```

## 2. 独立构建

下例适用于已有 Git 提交和远端的安装，REF 取已通过评审的完整提交号。首次归档部署可直接解包到另一空目录。候选版本的 .env 从其模板生成，逐项比对新增或废弃的键，不复制已有状态根和镜像标签。

```bash
set -eu
git fetch --tags origin
read -r -p '审核通过的完整提交号 ' REF
DEST="../wren-candidate-$(date +%Y%m%d-%H%M%S)"
git worktree add --detach "$DEST" "$REF"
cd "$DEST"
test "$(git rev-parse HEAD)" = "$REF"
bash scripts/ops.sh init
```

编辑候选 .env，使用新项目名、新标签和测试端口。先执行 preflight，随后用 `docker compose --env-file .env -f compose.yaml build ui` 仅制备镜像，或按[离线指南](DEPLOYMENT.md#offline-install)加载同一提交的镜像。另记候选 ID。

## 3. 从副本验收

用**原版本**执行[停写、备份与恢复](#backup-restore)。先验证原镜像能读副本，再停掉演练实例。把候选 .env 的 WREN_STATE_ROOT 指向已恢复的新目录。保持网络隔离，检查是否需要手工数据迁移。执行 check、up、status，不再运行 install。按[回归清单](../testing/ACCEPTANCE.md#testing)比对权限、数据、模型与导出；双版本对账有差异时保留两边的结果和 SQL。

## 4. 切换

演练之后原实例若有写入，需要在维护窗口重新停写，用最终快照恢复到另一个新目录并复验。停掉候选测试实例，确认旧端口已释放后，仅把候选入口切到约定地址，保留此前验证过的项目名、镜像与最终副本。重新执行 up 和 status。经用户入口验证登录、只读查询、权限拒绝，再恢复流量和任务。填写实际中断时长与版本。

## 5. 回退

健康未就绪、登录失败、出现越权或对账差异，立即停止候选并暂停流量。若未产生新写入，在原检出恢复原入口，以原镜像和原数据 up、status，重做同一组核对。若已产生写入，两侧都保留快照，先确认差异与补录责任，再决定回退。任何情况下都不要直接用旧引擎打开唯一的新格式数据。

<a id="backup-restore"></a>

## 备份与恢复演练

适用于本仓库 Compose 单实例。手工部署先执行[迁移前盘点](#migration-debian)。负责人应在升级前和每次改变存储结构前各制作一次快照，日常频率和保留期根据业务允许丢失的写入量确定。备份需要停机，把窗口告知所有使用方。

### 取得可核对的快照

1. 在仓库根执行 `bash scripts/ops.sh check`。记录镜像 ID、提交、数据路径、项目数量、最近发布版本和一条可复算的查询。确认其他实例没有共享此数据目录。确认本地镜像仍在，空间足以容纳快照及解压副本。
2. 暂停接入和定时触发，排空任务。操作员须能读取 UID 1000 的目录。命令失败立即停止本流程，保持现场并按[故障手册](OPERATIONS.md#troubleshooting)定位。

```bash
set -eu
umask 077
bash scripts/ops.sh stop
bash scripts/ops.sh backup
read -r -p '粘贴本次输出的 ZIP 绝对路径 ' ARCHIVE
test -f "$ARCHIVE"
sha256sum "$ARCHIVE" > "$ARCHIVE.sha256"
sha256sum -c "$ARCHIVE.sha256"
```

3. 快照包含凭据、授权和结果，按敏感数据加密保管，异机留存。单独保存对应镜像、环境配置、样例、外部连接授权清单。数据库服务器上的原始表需由数据源负责人另行备份。日常备份完成后按原配置执行 `bash scripts/ops.sh up`，核验入口再放行。切换窗口内保持停写。

### 还原到空路径

在同一终端、原版本仓库执行。异机先按[离线安装](DEPLOYMENT.md#offline-install)载入匹配镜像，配置好 .env，用 prepare 创建空的管理目录供脚本检查。确认文件来源与独立留存的摘要一致，原目录下生成的校验文件若含绝对路径，异机需手工对照摘要。

```bash
NEW_ROOT="/srv/wren-restore-$(date +%Y%m%d-%H%M%S)"
test ! -e "$NEW_ROOT"
bash scripts/ops.sh restore "$ARCHIVE" "$NEW_ROOT"
```

先限制复制环境的网络出站。检查托管文件引用、样例挂载与外部地址，确保不会回写原环境。下列变量仅在子 Shell 生效，端口和项目名必须空闲。若需保留副本供排查，用独立检出和 .env 管理它。

```bash
(
  export WREN_STATE_ROOT="$NEW_ROOT" COMPOSE_PROJECT_NAME="wren-drill-$(date +%s)"
  export WREN_WEB_PORT=14318 WREN_API_PORT=14818 WREN_LAN_PORT=14319
  export WREN_LAN_HOST='' WREN_LAN_CLIENT='' WREN_MCP_PUBLIC_ORIGIN=''
  export WREN_FIRST_VALUE='' WREN_REVIEW_LAB=0
  bash scripts/ops.sh preflight
  bash scripts/ops.sh check
  trap 'bash scripts/ops.sh stop' EXIT
  bash scripts/ops.sh up
  bash scripts/ops.sh status
  read -r -p '在本机 14318 端口核验后按回车停止演练 '
)
```

### 放行记录

|核对项目|通过标准|
|---|---|
|版本与路径|镜像 ID 匹配，副本使用新绝对路径，旧文件未被修改|
|身份与权限|原管理员可登录，低权限用户看不到受限项目及下载|
|数据|项目、关系、发布清单一致，基准查询的分组、行数、金额相符|
|恢复目标|记录快照时间、恢复耗时、最后可见写入和预计损失，满足约定|

若任一项不一致，保留副本和脱敏错误，停止切换。通过后按[升级手册](UPGRADE.md)决定是否接管。回收测试容器、归档、状态目录和凭据时，按所在组织的审批和保留策略执行。

<a id="migration-debian"></a>

## 升级、离线迁移与回退

### 先决定要恢复什么

Git 只可还原源码和构建说明。恢复业务还需要旧镜像、启动参数、数据快照、外部数据库授权、样例文件和密钥管理流程。预先记录负责人、维护窗口、可接受的中断时长和允许丢失的数据范围。缺少恢复验证时停在副本演练。

1. 记录旧容器名、镜像 ID、用户、挂载源与目标、端口、模型配置方式、试点范围和已发布版本。把清单留在受限位置，不复制含密钥的完整 inspect 输出到仓库。
2. 旧容器由既有脚本管理时仍用原脚本启停。保留原挂载的绝对路径。禁止同时启动旧容器与占用相同端口或数据的候选。新脚本只管理本仓库 Compose 项目。
3. 预演使用独立项目名、镜像标签、状态根和端口，关闭 LAN 与试点，限制网络，防止复制的任务、凭据或定时提醒触发外部操作。仅对授权范围内的副本进行读写。

按[离线安装](DEPLOYMENT.md#offline-install)制备镜像，并记录摘要。

### 快照与恢复

先排空运行任务、停写、核对源端计数和版本。以下为新 Compose 部署命令。首次接管手工部署需先用旧版的匹配工具停机备份，保留完整数据目录副本和旧容器。应用备份脚本只适配当前备份格式和引擎，跨版本先用原镜像恢复到新目录。

```bash
bash scripts/ops.sh stop
bash scripts/ops.sh backup
read -r -p '本次备份 ZIP 绝对路径 ' ARCHIVE
NEW_ROOT="/srv/wren-migrated-$(date +%Y%m%d-%H%M%S)"
test -f "$ARCHIVE" && test ! -e "$NEW_ROOT" || exit 1
sha256sum "$ARCHIVE"
bash scripts/ops.sh restore "$ARCHIVE" "$NEW_ROOT"
```

- 封装命令使用 `--include-secrets --include-results`。应用 ZIP 内含 SQLite 及选中的文件，自带逐文件校验。ZIP 未加密，需要受控加密存储并在另一台主机验证恢复。ZIP 不含日志、进程状态、样例原件和外部数据库。直接调用原生 backup.py 时默认还会排除部分凭据与结果，仍按敏感文件保管。
- 恢复会在新根下建立 data，保留 data.before-restore。完成后手工核查托管 DuckDB 路径、profiles、密钥、过期授权、外部地址和样例权限。按许可另行放置 sample-data。原目录及当前 .env 保持不变。
- 为候选创建独立检出目录与 .env，把状态根指向 NEW_ROOT，换项目名和端口。恢复后用 check、up、status，不要再 prepare。比对登录、组织/项目数、模型/关系、发布版本、历史运行、下载权限和至少一条可信只读查询。记录恢复耗时、偏差和结论。

### 切换与回退决定

上线前排空任务、再次停写并取得最终快照。通过副本回归后，在维护窗口将已验收版本切至目标入口。旧容器和原数据保持停用并保留。若健康、登录、权限、结果或数据对账任一失败，停止候选。无新增写入时恢复原端口、原镜像与原快照，再复核同一批指标。有新增写入时先冻结并保存差异，评估补录与数据丢失，再由业务负责人决定回退。禁止用旧程序直接打开已经升级的唯一数据副本。

不要用 git pull 覆盖正在运行的手工目录。更新应在受管检出目录中完成，保留上个提交号与镜像 ID。
