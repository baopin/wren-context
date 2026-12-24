# 代码来源与许可证

## Classic UI

产品标签：0.29.1；包版本：wren-ui 0.32.2；固定提交：a431a7697e779544a5773b5760dbbd12dc13c9fe。

上游：[Canner/WrenAI](https://github.com/Canner/WrenAI/tree/a431a7697e779544a5773b5760dbbd12dc13c9fe/wren-ui)。遵循上游 AGPL-3.0，根目录 LICENSE 保留原文。每个迁入文件原路径和 SHA-256 记录在 reuse-manifest.json。修改后的对应源代码、锁文件和构建脚本随本项目提供。

实际迁移的模块包括关系图及节点/连线、Ace 编辑器封装、结果表格、Vega 图表及规格转换器、PageLayout、PostgreSQL 连接表单、样式和图标。旧 GraphQL 生成文件仅保留组件所需展示类型与枚举，已移除运行时 gql 导入；没有运行旧 resolver、AI 服务调用或旧引擎。

复用文件数不等于产品复用比例。尚未在浏览器验收过的模块在清单里保持待验证状态。

## WrenAI 0.18.0

固定提交：f9444152150b89065481276a136ce6cea8ddfeb6。Python 源码位于 vendor/wren，Apache-2.0 文本在 vendor/LICENSE-WREN；原生 wren-core-py 固定为 0.8.2。未将全部上游代码一概改为 AGPL；上游 Apache 权利声明保留。

## 其他依赖

[依赖明细](DEPENDENCY-LICENSES.json) 按 requirements.lock 的包名与版本覆盖 Python 应用依赖，按 web/package-lock.json 的安装路径与版本覆盖 npm 非根节点。Python 记录中的 source 对应发行元数据来源。98 项取自基准镜像的 importlib.metadata；旧镜像单独加载 MySQL 库，未发现匹配的包记录，故 mysqlclient 2.2.7 单独采用 [PyPI 发布信息](https://pypi.org/project/mysqlclient/2.2.7/)。license 为空时保留原始分类器。系统包、pip、Node、基础镜像和样例授权需在发版时独立盘点。本文件不替代制品的许可文本与分发审查。

更新流程见[发布核对](testing/ACCEPTANCE.md#release)。复用清单中的 original_sha256 属于上游版本，current_sha256 描述当前仓库文件，modified 表示两者是否不同。更新摘要前先逐项检查差异，保留原提交、原文件名和授权。首次入库前已有十处摘要漂移，调整记录时没有覆盖组件源码。

JavaScript 精确依赖与传递依赖记录在 web/package-lock.json；Python 核心依赖记录在 requirements.txt。发布时应同时保留安装包自带的第三方许可证。运行库下载来源与 SHA-256 在 config/*lock.json；它们不属于 Classic UI 代码。

源码分发请排除 data、work、.venv、.runtime、node_modules、.next、任何 .env 和密钥。对外提供修改版服务时，应向远程用户提供本项目对应源码获取入口；可将完整源码包放到自己的源码仓库或受控下载页。
