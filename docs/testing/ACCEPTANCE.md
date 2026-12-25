# 验收与发布判定

相关章节　[回归场景与反例](#testing) · [发布检查表](#release)

复制 [49 项模板](acceptance.csv) 到受控测试区，每轮使用同一候选提交和数据快照。行中的章节、角色、优先级、前置条件、操作、通过条件与失败处置来自[全局需求](../product/PRD.md)。历史证据见[状态报告](../product/IMPLEMENTATION-STATUS.md)。

## 研发自检

```bash
git diff --cached --check
for f in scripts/*.sh tests/*.sh scripts/python; do bash -n "$f"; test -x "$f"; done
python3 scripts/package_source.py
python3 scripts/check_release.py
python3 scripts/check_ui_theme.py
python3 scripts/package_migration.py
docker compose --env-file .env.example -f compose.yaml config -q
```

核对源码清单涵盖 Git 文件、ZIP 内文件哈希与工作树一致、49 个需求键对应、主题规则通过。迁移包在 artifacts 内；检查未包含认证信息、日志、样例或运行目录。实际发布还需从独立克隆重新构建、安装并验证下载的源码包。

## 隔离测试

先构建待测镜像并确保本机有 PostgreSQL 16 镜像和五套[样例](../deployment/DEPLOYMENT.md#sample-data)。临时 PostgreSQL 的 trust 认证仅供断网测试，禁止切换到宿主网络。测试脚本通过临时数据库容器仅在独立网络命名空间监听回环地址，测试结束停止该容器。必须使用授权的干净样例目录。示例中的镜像名与目录请按实际修改。

```bash
WREN_TEST_IMAGE=wren-context:local \
WREN_TEST_SAMPLES=/srv/wren-context/sample-data \
bash scripts/test-isolated.sh
```

查看两批结尾的通过、跳过和失败计数。跳过项不能计通过。默认直接运行 pytest 时，真实 PostgreSQL 模块需要额外显式开关，切勿指向生产数据库。单元测试不能替代浏览器、模型出站或用户收益验收。

## 手工与发布检查

1. Chrome + Playwright 从新会话访问，记录版本、入口和异常。登录后用空白项目导入练习 CSV，比较独立计算与显示，刷新并核对权限；重复一次未授权读取。操作只在隔离副本完成。
2. 在有时间列、无时间列、缺失分组、多对多、陌生字段及无关联场景核对口径。覆盖至少一个分母为零、一个舍入后接近零和一个标签缺失样本。来源计数与结果逐组对账。
3. 分别记录普通成员和管理员通过页面、API、MCP 的身份、审批、返回值与撤权结果；检查出站、审计、预算。真模型只使用已批准的配置和数据。
4. 停机备份并恢复至独立目录，对比项目、发布、授权和查询。记录恢复时间与回退条件。危险操作放在最后，只操作可丢弃项目。
5. 每项记录实际值、状态、证据位置、缺陷、复核人和日期。安全、越权、结果误导、恢复失败直接阻断发布。缺条件记阻塞，未跑记未执行。用例编号有变动时同时更新两表和校验脚本。

## 证据交接

在受控目录按「版本 / 执行日期 / 需求编号」留存证据，使用 [acceptance.csv](acceptance.csv) 中的主责角色分派工作。每份记录填写镜像 ID、Git 树号或提交、数据快照、身份、实测时间、期望与实际值、证据路径、复核人和日期。未取得原始证据或签认时保留空缺及原因，不为历史记录补造日期、身份或结论。

完成[技术回归](#testing)后，由对应主责角色和复核人按 [PRD](../product/PRD.md) 第 18 章确认。是否允许扩大部署范围以[实施状态](../product/IMPLEMENTATION-STATUS.md)和当轮签认共同判断。

<a id="testing"></a>

## 回归场景与反例

|路径|通过标准|
|---|---|
|安装、停机及恢复|docker 在无 .env 时自动安装、复用本地镜像、重复启动保留数据，credentials 拒绝重定向，改密后旧凭据失效。同网段浏览器按终端网址登录，验证容器名、重复启动及仅本机模式。监听归属不符时健康检查失败，preflight 拒绝占用端口；已有数据、容器、旧镜像均不得误装；异目录恢复可登录和对账|
|Chrome 与 Playwright|登录、空项目、上传、返回首页、运行[三行订单练习](../user/QUICK_START.md)，刷新后仍能查询|
|权限与集成|验证[角色](../user/USER_GUIDE.md#permissions)、[密钥](../api/API_REFERENCE.md)和 [MCP](../api/MCP.md)正反例，拒绝时不能回传旧结果|
|界面|宽屏、窄屏、侧栏展开与收起，操作按钮、弹窗与危险语义符合[界面规范](../development/DEVELOPMENT.md#ui-style)|
|分析|先封存期望值，核对行数、金额、单位、日期、缺失组和分母；模型测试单列模型名、授权与成本|
|恢复与回退|核验原镜像、原数据和新副本隔离，演练无新写入与有新写入两种判断|

业务放行仍需按[验收清单](ACCEPTANCE.md)提供对应证据。没有实际执行的项记录为待验或阻塞，不能从测试总数推算 PRD 通过率。

<a id="release"></a>

## 发布检查表

由发布负责人维护一份受限记录。先核查源码，再发布仓库版本，最后按环境安排部署。各环节单独签认。

### 代码与制品

- [ ] 按[贡献流程](../../CONTRIBUTING.md)审查暂存文件、源清单、脚本权限和作者。首次提交前无远端时，记录 git write-tree 的树号。树号不能当作可拉取的提交号。
- [ ] 复核[变更日志](../../CHANGELOG.md)、参数模板、数据库兼容性、[许可来源](../THIRD-PARTY.md)与[安全检查](../../SECURITY.md)。匿名源码下载范围内无客户资料、运行状态和密钥。
- [ ] 从干净检出执行[回归测试](#testing)。记录普通构建和离线验证分别覆盖了哪些环境。制品按下列方式计算摘要，保存在交付记录中。

```bash
cd artifacts
sha256sum wren-context-source.zip wren-context-debian-source.tar.gz > SHA256SUMS
sha256sum -c SHA256SUMS
```

### 发布与切换

- [ ] 核对 GitHub 所有者、预期可见性、成员权限和预期远端。批准后推送，使用另一空目录从远端克隆，核对提交号与树号。仅限审核过的版本打标签。
- [ ] 记录目标平台、镜像 ID、提交、校验值、配置差异与运行范围。保留原镜像和[已验证的恢复副本](../deployment/UPGRADE.md#backup-restore)。
- [ ] 核对业务验收、维护窗口、回退负责人和可接受损失。未放行的功能保持关闭。按[升级步骤](../deployment/UPGRADE.md)切换并从实际入口验证登录、数据和撤权。
- [ ] 观察失败率、任务延迟、磁盘和授权异常。异常时按预案停写并记录决定。补录实际版本、耗时、问题和遗留项。

### 交接表

|项目|应填写的内容|
|---|---|
|版本|仓库、提交、树号、标签、镜像 ID、引擎和原生库|
|范围|变更项、配置差异、适用平台、受影响项目和开关|
|证据|归档摘要、测试结果、警告、跳过项、真实库与签认状态|
|回退|原版本、快照时间与受限位置、恢复耗时、写入处理|
|结论|负责人、日期、批准或阻塞原因、复核日期|
