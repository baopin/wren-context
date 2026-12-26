# 日常运维

相关章节　[脚本索引](#scripts) · [故障排查](#troubleshooting)

使用独立检出目录及对应 .env，先确认当前 Docker 上下文确属本机。以下参数均接在 `bash scripts/ops.sh` 后。已有独立 docker run 容器仍由其原有脚本管理。

|动作|何时运行|预期与失败处理|
|---|---|---|
|docker|首次启动或重新启动同一实例|自动初始化，优先复用配置的本地镜像，缺少才构建。检查健康后打印地址。已有项目或数据不匹配时停止|
|credentials|首次账号登录|仅在受控交互终端显示初始凭据。禁止重定向或写入日志，改密后请用新密码|
|init|第一次准备|以受限权限创建 .env。重复执行保留原配置|
|preflight|实例尚未启动|在本机试绑定回环和可选 LAN 地址，立即释放。已有实例在运行时端口冲突属预期。无法代替网络或防火墙验证|
|install|新的空环境，镜像标签尚未占用|构建后准备状态根并启动。失败时检查镜像与状态目录，禁止盲目重装|
|install --offline|已核验并导入指定镜像的新实例|不构建、不拉取。标签不存在时停止|
|prepare|手工分步安装|只创建空状态目录一次。已有 data 时改用 check|
|check|核对已准备的实例|解析实际 Compose 配置并检查目录权限、端口范围和地址格式，不探测可用性|
|build|需要构建新版本|使用未占用标签。build 本身可能覆盖同名标签，先保留旧摘要|
|start、up|已有镜像和数据|按当前配置创建或启动服务，最多等待 Compose 就绪 90 秒，再检查首页和健康接口|
|status|运行中巡检|显示容器状态及 ready。停止时无法 exec，单看状态用 docker compose -f compose.yaml ps -a|
|logs|启动失败|显示容器最后 60 行，子进程另查 data/logs。分享前脱敏|
|stop|计划停机|先排空任务。保留容器和数据，核对已停止|
|restart|计划重启|先检查再停启。有中断，未完成任务可能失败，不自动重放|
|backup、restore|停机快照与独立恢复|按[恢复手册](UPGRADE.md#backup-restore)指定独立路径。备份不会自动重开原服务|

## 班前检查与告警

```bash
bash scripts/ops.sh status
docker compose --env-file .env -f compose.yaml ps -a
df -h /srv
docker compose --env-file .env -f compose.yaml stats --no-stream
```

将 /srv 换成实际存储所在文件系统。记录时间、版本、容器健康与重启计数、磁盘剩余量、最近成功备份与演练日期。对外入口再从允许的终端检查登录页。远程模型和业务库连通性另行验证，健康巡检不提交付费问答。持续不健康、磁盘不足、备份丢失或越权立即通知责任人并暂停变更。告警阈值按现场基线设置；仓库未部署集中监控或外发通知。

## 主机重启与退役

默认 restart 为 no。开机后确认 Docker 和持久化磁盘挂载正确，执行 check、start、status。确需跟随 Docker 自动启动时，先在维护窗口评估挂载顺序，再将服务 restart 改为 unless-stopped，运行 up 并在隔离主机演练重启。健康变红本身不会触发退出重启。

退役时先核对项目名、保留期和快照，再 stop，撤销调用身份并核对定时任务。需要移除本 Compose 项目的已停止容器时，复核后执行 `docker compose --env-file .env -f compose.yaml down`。独立绑定的状态目录另按数据保留流程处理。不要用全局清理命令。

<a id="scripts"></a>

## 脚本索引

命令相对仓库根目录。Python 运维脚本使用主机 python3，业务脚本通过 ./scripts/python 加载项目环境。Docker 与原生两种管理方式不能混用。

|文件|职责与前置条件|副作用或检查点|
|---|---|---|
|ops.sh、ops.py|Compose 初始化、端口预检、安装、构建、启停、状态、日志、离线备份与恢复|init 不覆盖 .env。install 和 prepare 限新目录，restore 限不存在的目录。stop 有停机影响。见[命令与失败处置](OPERATIONS.md)|
|health.py|通过 Web 访问健康与首页|Linux 上核对 Web、API 和已启用的 LAN 监听归属。限单一远程客户端时从该客户端另验 LAN。模型和登录单独验证|
|install.sh、python|安装锁定依赖，设置 vendor 和运行时路径|联网并写 .venv、前端构建和源码包|
|container.py、manage.py|容器进程与原生 API、Web 生命周期|写 PID 与日志，使用一致的数据目录及端口|
|demo.py、smoke.py|建立合成演示并验证按区域汇总|demo 写入项目，限定独立目录；smoke 预期为 90、200|
|prepare_samples.py|按名称准备四套离线样例|另备 Olist，见[样例说明](DEPLOYMENT.md#sample-data)，需要有权使用的输入|
|backup.py|离线快照与恢复，含文件摘要校验|原生 restore 会重命名原数据目录，应优先使用受保护的 ops 入口|
|package_runtime.py、package_web.cjs|仅在 Docker 构建阶段运行|从构建目录提取 Python 运行环境、Node 和 Next.js 实际使用的文件，保留自定义 Web 入口。不得在宿主机的业务目录直接运行|
|package_source.py、check_release.py|按显式清单构建并校验对应源码|在 artifacts 写出 ZIP，检查额外条目、相对链接与需求编号|
|package_migration.py|生成 Debian 源码 tar.gz，校验归档|不含运行环境、日志、数据库、凭据或样例|
|check_ui_theme.py|扫描源码与编译样式|需与浏览器实测一起使用|
|test-isolated.sh|用指定本地镜像与临时 PostgreSQL 分两批跑 pytest|要求完整样例；不共享宿主机网络|
|bootstrap_compat.py|历史兼容环境下载、校验与安装|仅供旧环境复现，非标准部署步骤，会写运行库|
|postgres-test-setup.sh|历史 PostgreSQL 13 初始化|仅限专用隔离环境，涉及 trust 认证，不在共享主机运行|
|tests/run-browser-data-*.sh|单机浏览器接入回归|使用独立 PG15、Node、Chromium、可执行临时目录及空闲端口，按需设置 WREN_TEST_PGROOT 与 WREN_TEST_BROWSER|

tests 下其他 browser-*.cjs、基准脚本和模型题集属于研发工具。执行前逐项检查它们的登录、端口、写入、数据及模型调用条件。不要把历史脚本直接当成自动发版流程。

### 按场景选命令

|场景与入口|成功信号|重复执行及失败处置|
|---|---|---|
|[部署](DEPLOYMENT.md)中的 ops.sh 和 ops.py|首次启动显示 ready，status 返回健康|init 保留现有配置，install 只供空环境。失败后先查[状态和日志](OPERATIONS.md)|
|[原生运行](../development/DEVELOPMENT.md)中的 install.sh、scripts/python、manage.py、health.py|构建完成，两个回环探针通过|安装会重建依赖，重复启动可能被拒绝。不要混用容器和原生 PID|
|demo.py 和 smoke.py|两地区合计分别为 90 和 200|demo 只在空白测试目录执行一次，对账失败先核对输入|
|[样例准备](DEPLOYMENT.md#sample-data)中的 prepare_samples.py|目标目录有相应文件，样例验证通过|中断后保留残缺目录供检查，换空目录构建|
|[停机恢复](UPGRADE.md#backup-restore)中的 backup.py|摘要匹配且新目录可启动|每次恢复使用新路径，不复用部分恢复的目录|
|[构建与回归](../testing/ACCEPTANCE.md#testing)中的检查和归档命令|显示 passed、主题检查通过、两批测试均成功|打包重新生成制品，失败的包不得交付。先核对清单和工作树|
|容器入口 container.py|由 Compose 启动，healthcheck 报 healthy|不要在已运行的容器内再启动一次|
|历史 bootstrap_compat.py、postgres-test-setup.sh|仅用于复现旧环境|普通部署禁止照搬历史依赖或认证选项|

<a id="troubleshooting"></a>

## 故障排查

先记录时间、部署版本、访问地址、身份角色、请求 ID 和最近的变更。禁止贴出完整 .env、Cookie、请求头、口令或包含真实业务数据的截图。

|症状|最短验证路径|下一步|
|---|---|---|
|clone 拒绝访问|核对仓库所有者、SSH 身份及只读权限|向仓库管理员申请访问，地址中不要携带令牌|
|Docker Hub 或包源失败|记录失败域名、响应状态和构建步骤|检查获准的网络、证书和软件源，或换已验收的[离线包](DEPLOYMENT.md#offline-install)。不跳过 TLS 验证|
|显示 Local only|检查 iproute2、默认路由和 .env 的 WREN_LAN_HOST|指定服务器实际私网 IPv4 后执行 docker，使用 Open 后的地址|
|端口或网卡不可用|停机状态执行 preflight，查看 ss -lnt 和 ip addr|分配新端口或正确网卡，勿停止未知进程|
|已有状态、标签或容器|核对 compose ps -a、镜像 ID 与目录|已有实例用 check、up。首次失败已建镜像而目录未创建时，核准后可用 install --offline|
|目录权限失败|检查状态根和三个子目录的属主、权限、挂载|UID 1000、0700。恢复误挂载前先停服务，不对已有目录递归放权|
|容器存活但不健康|status、logs、data/logs/api.log 和 web.log|先查磁盘、SQLite、API，再查前端。确认无进程使用前不可移动 PID 和锁文件|
|同机正常，远端 403|比较地址、LAN_CLIENT、网段、Host 及 Origin|使用准确的私网地址和端口，复查防火墙。MCP 单独核对 HTTPS 来源|
|登录失败|确认访问实例、账号和首次凭据是否已经更改|修改后的密码优先，不反复尝试，不删除 SQLite 重置账号|
|样例不可选|确认样例目录、文件名、权限与项目当前状态|按[样例说明](DEPLOYMENT.md#sample-data)补齐只读资产或使用 CSV，不重置业务项目|
|只有 SQL 编辑器|检查模型配置和测试结果|按[模型指南](../user/USER_GUIDE.md#model-configuration)验证。SQL 可用不能证明推理成功|
|API 202 或结果不全|保留 id、Location、truncated、totalRows|使用原密钥读取原任务，检查审批和截断，不重复提交|
|升级后口径或权限变化|冻结候选写入，保存旧、新证据|按[回退条件](UPGRADE.md)处理，有新增数据时先对账|

升级到维护人前，附最小复现、脱敏输出、影响范围、是否已停写、最后可用版本及能否恢复。
