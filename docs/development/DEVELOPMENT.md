# 开发环境与修改流程

相关章节　[Wren Context UI 长期界面约定（2026-12-14）](#ui-style)

## 建立独立环境

以 Linux x86_64 为基线。先阅读[架构](ARCHITECTURE.md)和[贡献约定](../../CONTRIBUTING.md)。生产服务由 Compose 管理时，请在另一检出和独立数据目录开发。不要在运行实例的挂载目录内执行测试。

1. 准备 Python 3.12、venv、Node 22、npm 及 [Dockerfile](../../Dockerfile) 中的编译依赖和数据库驱动。确认当前账号能写工作区。
2. 按[原生开发步骤](../deployment/DEPLOYMENT.md)执行 install.sh。它会安装 Python 和 npm 锁定依赖，生成样式、构建前端、打包并检查源码。首次安装需要访问软件源。
3. 新建一个仓库外的空路径。下列命令在同一 Bash 会话运行，确认端口空闲后再启动。启动前不要导入真实生产密钥。

```bash
set -eu
export WREN_UI_DATA=$(mktemp -d)
export WREN_WEB_PORT=14318 WREN_API_PORT=14818
export WREN_LAN_HOST='' WREN_LAN_CLIENT=''
./scripts/python scripts/manage.py start
./scripts/python scripts/health.py
```

在本机 Web 端口完成[快速上手](../user/QUICK_START.md)。结束后在同一终端执行 `./scripts/python scripts/manage.py stop`。按敏感数据要求处理实验目录。仅使用 npm run dev 无法覆盖正式 Web 代理、进程管理和网络访问控制。

## 按现象定位

|现象|入口|最小回归|
|---|---|---|
|页面布局与交互|web/src/components/context、web/src/styles|[主题要求](#ui-style)、Chrome 宽窄屏和键盘操作|
|登录、组织与项目|server/app.py、storage.py、project_access.py|两种角色、跨项目拒绝与撤权|
|导入和模型|server/data_setup.py、runtime.py|空值、类型、主键和联表行数|
|问答与执行|server/jobs.py、worker.py、runtime.py|有日期与无日期、审批、失败和取消|
|MCP、API 与历史|server/mcp_routes.py、organization_mcp.py、app.py|拒绝、授权、查任务与撤权|
|制品或运行异常|scripts/ops.sh、ops.py、container.py、manage.py|空目录安装、重启、旧镜像拒绝、异目录恢复|

## 完成交接

先保留可复现的失败用例，再在相同数据与权限下验证改动。前端运行 `npm run styles --prefix web`、`npm run typecheck --prefix web` 和 `npm run build --prefix web`。改动上游复用文件时人工复核当前摘要、原始摘要和改动标记。依赖变化同时更新锁文件和来源清单。增删文件后重建源码列表，执行[测试](../testing/ACCEPTANCE.md#testing)，把差异和待验项目写进[发布记录](../testing/ACCEPTANCE.md#release)。

<a id="ui-style"></a>

### Wren Context UI 长期界面约定（2026-12-14）

后续所有新增和修改的 UI 都必须沿用 Wren Context 首页标志、组织徽标和首页选中态的青色风格。采用共享主题，详见 docs/development/DEVELOPMENT.md。覆盖设置及全部子页、新建组织、新建项目、首页、建模、知识、API、数据连接、弹窗、下拉菜单及所有交互状态。禁止引入默认蓝色主题或单独用页面色覆盖。保留危险/警告/成功等语义、图表分类色和数据源品牌标志。交付前运行 python scripts/check_ui_theme.py 和 Chrome + Playwright 核验。

#### 调色与组件

- 首页图标与组织徽标主色为 `#24676A`，悬停为 `#205C60`，按下为 `#164E50`。导航选中底为 `#E8F0EF`，页面背景为 `#F7F9FA`，卡片和弹窗为白色，正文为 `#243842`。
- 在 web/src/styles/antd-variables.less 维护组件库及公共颜色。layouts/global.less 导出 CSS 变量。组件使用 var(--wren-accent)、var(--wren-selected)、var(--wren-page)、var(--wren-surface)、var(--wren-ink)、var(--wren-line) 等，图标优先继承 currentColor。theme.css 管理浮层和通用状态。只引入一份编译后的 classic.css。
- 保持原有布局、功能和文字。选中状态同时使用勾选、下划线、描边等原有提示。区分普通、悬停、键盘焦点、按下、选中、禁用和错误。保留危险操作的红色。图表数据、代码高亮和品牌标志可保留自身配色。
- 修改 Less 后运行 npm run styles --prefix web，再运行 python scripts/check_ui_theme.py 和 npm run build --prefix web。Chrome 验收时检查实际计算颜色，包含挂载到 body 的弹窗、下拉、日期和筛选等浮层。危险区域只读查看，禁止触发重置、退出、删除和其他未授权操作。

使用[三行订单练习](../user/QUICK_START.md)建立可公开展示的空项目、上传、首页与建模页面。更新截图前核对浏览器尺寸和项目内容，隐去真实组织、地址和账号信息。截图只用于界面对照，按钮和表单另做真实交互验证。

### 交互核对

在宽屏和窄屏分别验证展开、收起侧栏、长文本、表格横向滚动及键盘操作。按 Tab 时焦点清晰，弹窗关闭后焦点回到触发位置。检查空白项目、文件格式错误、加载中与请求失败等状态。记录视口、缩放、Chrome 版本、复现步骤和异常截图到受控验收目录，按[验收规则](../testing/ACCEPTANCE.md)留证。
