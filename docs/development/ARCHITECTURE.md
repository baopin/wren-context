# 架构设计与运行边界

相关章节　[本地存储与数据迁移](#database)

## 运行拓扑

```text
同机浏览器  ── 127.0.0.1:3018 ──┐
受控内网    ── 私网地址:3018  ──┤  自动识别或指定，限制 Host、Origin 和来源
                               ▼
                 web/server.cjs  → Next.js 页面与静态资源
                               │  /api/ 与 OAuth 元数据
                               ▼
              127.0.0.1:8018  → Uvicorn / FastAPI
                               ├─ storage → SQLite、项目目录、凭据、结果
                               ├─ jobs → worker → Wren / DuckDB / 远端连接器
                               └─ 按配置调用推理与嵌入端点
```

默认端口为新安装值。使用 Linux 主机网络，容器内的回环与宿主机共享。这里没有单独的数据库服务、反向代理容器或模型服务容器。已有实例的端口、用户、挂载和试点范围以部署记录为准。Compose 不会探测或接管旧容器。

## 组件和约束

- `scripts/container.py` 启动和停止 `scripts/manage.py` 管理的一组子进程。后者写入数据目录的 `services.json` 和 `logs/`。容器进程存活不能保证子服务健康，需要单独探测。单机单写，禁止两个实例共享数据目录。扩成多副本前须解决会话、进程锁、任务归属和共享文件一致性。
- `web/src` 负责界面，`web/server.cjs` 为正式入口。单独执行 Next 的 start 命令会绕开自定义入口。局域网监听只允许私有 IPv4，默认限定同一 /24。浏览器请求使用同源路径。
- `server/app.py` 注册接口，`storage.py` 管理本地状态。组织身份、项目访问、密钥与授权分别由项目访问控制、密钥与 MCP 模块协作检查。前端隐藏控件无法替代服务端权限校验。
- `scripts/python` 将 vendor 放在 Python 搜索路径前端。核对引擎时同时检查 `vendor/wren`、Python 锁文件和原生核心包。健康接口的 engine 字段是声明值，实际升级还需验证导入来源、版本与执行结果。
- `server/embeddings.py` 可调用嵌入端点，将已发布知识的向量缓存到项目文件，查询向量不持久化。没有独立向量数据库依赖。缓存指纹包含版本、权限摘要和内容。撤权、过期和备份清除都需要单独验证。

## 请求生命周期

1. 登录后在当前组织与项目内取得可见范围。首页根据模型、字段与关系给出候选问题。凭元数据可判断能分析什么，不能据此断言实际异常。
2. 建模、知识和连接修改经过版本检查与发布。问答应绑定经过授权的上下文，模型输出仍须经过规则、规划、审批与运行限制。查看 `jobs.py`、`worker.py` 和 `runtime.py` 定位执行差异。
3. 结果的行数、截断、单位、分母和覆盖范围随展示一起核对。更多聚合、追问和复用可能受试点开关限制。外部模型调用与本地计算分开审计。
4. 连接、权限、发布或指标变化后，对比历史快照与当前请求。重点重测旧结果下载、缓存、订阅与外部入口；撤权后旧链接不得恢复读取权。

## 存储与恢复单元

|位置|用途|迁移约束|
|---|---|---|
|data/app.sqlite|用户、对象和业务状态|停写并使用 SQLite 一致快照，与文件同时恢复|
|data/projects、profiles|上下文、发布、托管文件和连接描述|保留实际路径，跨目录恢复后核验数据库引用|
|data/secrets.json、.connection-key、bootstrap-admin.json|敏感运行配置，部分文件按场景生成|只在受控备份中保留，禁止入库|
|data/runs、logs|结果与运行日志|按保留期处理，备份脚本不含日志|
|sample-data|可选导入源|单独只读挂载，按许可保管|
|artifacts|对应源码包|随构建重新生成，不承载项目数据|

## 故障与演进

页面异常先查 Web 和静态资源，健康返回 503 查元数据库，执行失败再定位驱动、权限、模型端点和查询限制。切换引擎时固定旧版、候选版、数据快照与题集，比较每种方言的规划、结果、多入口权限、延迟和恢复。经过 EN01、EN02、RL01、RL03 后再决定推广。

## 写入、锁与缓存

组织下有多个项目，直接成员和组织组共同决定项目角色。项目关联连接修订与发布版本。执行记录引用项目、对话和发起人。复现差异时先核对三者，再比对运行时的连接修订、发布标识与当前定义。对象的归属不能只从页面显示名称判断。

API 在数据目录对 service.lock 申请独占文件锁。停机备份也必须取得该锁，且会检查 services.json 中的 PID。文件存在本身不说明有进程持锁。应先确认容器、挂载目录、进程命名空间和在途任务，不删除锁文件强行并行启动。

已发布知识向量写入项目的 embedding-cache 目录。发布标识、嵌入配置修订、权限摘要或分块文本改变会影响指纹。缓存未命中会重新计算，旧缓存是否物理清除要单独核实。撤权测试需覆盖同一查询、历史结果和旧副本。

## 维护入口

用户身份及密钥边界见[角色与授权](../user/USER_GUIDE.md#permissions)。元数据库和文件必须一起恢复，详见[存储结构](#database)。变更 SDK、驱动或原生库前先按[兼容性评审](ENGINE_UPGRADE.md)核对查询、权限和快照格式。

<a id="database"></a>

## 本地存储与数据迁移

应用使用单实例本地状态。宿主机 WREN_STATE_ROOT/data 对应进程的 WREN_UI_DATA。应用元数据、项目托管数据和外部业务数据库分别管理。元数据正常不代表外部表可读。

### 元数据库

[storage.py](../../server/storage.py) 定义 app.sqlite 表结构。表间的业务归属和鉴权由服务逻辑共同维护。不要手工修改角色、口令、JSON 或编号映射。

|表|关键字段|用途与核对方法|
|---|---|---|
|users|id、name、role、salt、password|账号及认证信息，仅比对授权账号总数|
|sessions|id、user_id、csrf、expires|会话和过期时间，恢复后检查旧会话策略|
|objects|kind 与 id 组成主键，owner、project、data|业务对象与 JSON 内容，按类型比对数量并抽查发布引用|
|workspace_ids|kind 与 internal 组成主键，number 全局唯一|内部 ID 和 10000 至 99999 的显示编号映射，迁移须保留|
|audit|id、at、user_id、action、target|按时间和动作核对关键事件，避免在工单传播目标明细|

### 只读检查副本

仅在已授权、停写且完成一致性恢复的副本上运行。使用有读取权限的账号，DB 指向副本的绝对路径。不会输出密码、会话和对象内容。

```bash
python3 - "$DB" <<'PY'
import pathlib, sqlite3, sys
path = pathlib.Path(sys.argv[1]).resolve(strict=True)
db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
try:
    print("quick_check", db.execute("PRAGMA quick_check").fetchall())
    for table in ("users", "workspace_ids", "audit"):
        print(table, db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0])
    for row in db.execute("SELECT kind, COUNT(*) FROM objects GROUP BY kind ORDER BY kind"):
        print(*row)
finally:
    db.close()
PY
```

quick_check 应为 ok。对象数量与停写基线比对，记录因演练新增的登录和审计差异。还要从应用复核授权、项目编号和发布内容。

### 文件与兼容性

- 托管 DuckDB 文件、模型清单、配置及结果必须与数据库同一时间点恢复。恢复程序会尝试重绑托管 DuckDB 的路径，仍应通过实际查询确认副本未读到原环境。
- 外部数据库、可选样例和环境参数不随 SQLite 迁移，按[备份手册](../deployment/UPGRADE.md#backup-restore)分开准备。
- 新字段须明确旧对象缺省值、写入时机、重复运行是否安全和回滚方式。在旧快照副本上升级、重启两次并对账。破坏性变更必须保留原镜像和原数据，不直接覆盖唯一副本。
