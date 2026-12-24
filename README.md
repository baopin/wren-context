# Wren Context UI

[文档中心](docs/README.md) · [首次使用](docs/user/QUICK_START.md) · [运维](docs/deployment/OPERATIONS.md) · [接口](docs/api/API_REFERENCE.md) · [开发](docs/development/DEVELOPMENT.md) · [变更](CHANGELOG.md)

从数据连接到可复核回答的自托管工作台。业务用户可以先看可用主题、选择问题、核对口径，再查看结果与依据。数据管理员维护连接、模型、关系和权限。无推理模型时先验证连接、建模和手工 SQL。

**当前基线**　2026-12-21 的应用代码，WrenAI Python 0.18.0、wren-core-py 0.8.2、Next.js 15.5.29。前端复用了 Classic 组件。标准拓扑为一个 Linux 容器、一个 API 进程和一个 Web 进程。无需额外启动 Classic、Qdrant 或旧版 Ibis 服务。模型端点、业务数据库、可选样例和运行数据独立管理。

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

需要 Linux x86_64、Git、Bash、Python 3.10+、Docker Engine 与 Compose v2，执行用户为可操作本机 Docker 的 UID 1000 或 root。先确认有权访问基础镜像及依赖源。已有实例请直接阅读[迁移流程](docs/deployment/UPGRADE.md#migration-debian)。下面的 OWNER 是占位符。用有读取权限的 SSH 身份克隆；拿到源码压缩包可直接解压并从仓库根目录执行 init。

```bash
git clone git@github.com:OWNER/wren-context.git wren-context-ui
cd wren-context-ui
bash scripts/ops.sh init
# 编辑 .env，指定新的独立 WREN_STATE_ROOT 和唯一的本地镜像标签
bash scripts/ops.sh install
bash scripts/ops.sh status
```

已有经过验证的本地镜像时，将 install 改为 `install --offline`，参见[离线安装](docs/deployment/DEPLOYMENT.md#offline-install)。已有数据目录请用 check 和 up。安装脚本要求本地 Docker 已可用；不安装系统组件。标准 Dockerfile 在空缓存机器上的联网构建尚待验证。

打开部署主机的 http://127.0.0.1:3018/ 。首次凭据由管理员在状态根目录下的 `data/bootstrap-admin.json` 本地读取。远程电脑需要显式启用局域网入口。健康检查只能证明 Web、API 和元数据库响应。登录、样例导入、模型调用、真实库权限须分别验证。默认没有样例文件、模型密钥和旧项目。

首次用户名为 `admin`。后台显示 ready 后，先在新项目导入[三行订单练习](docs/user/QUICK_START.md)核对总额 290，再按[模型配置](docs/user/USER_GUIDE.md#model-configuration)测试自然语言提问。尚未配置模型时可以先使用 SQL。页面截图取自隔离实例，未使用客户数据。

## 日常管理

```bash
bash scripts/ops.sh stop
bash scripts/ops.sh backup
bash scripts/ops.sh start
bash scripts/ops.sh restart
```

备份含敏感内容，移入加密的独立存储。Git 仅保存可构建源码与脱敏文档。应用有对应源码下载入口，仓库即使私有也不能将内部材料混入发布包。当前候选的验证范围与未完成事项见[实施状态](docs/product/IMPLEMENTATION-STATUS.md)。
