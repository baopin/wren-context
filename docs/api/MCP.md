# MCP 客户端接入

本页面向需要让外部 AI 客户端调用项目工具的管理员。普通网页问答和项目 API 调用不依赖 MCP。真实数据或元数据可能进入外部客户端，先确认接收方和使用范围。

## 从默认关闭开始

1. 在「设置 → 组织 → MCP」查看组织开关和项目列表，搜索目标项目并检查开放状态。组织启用、项目开放、用户有权访问和客户端完成授权是四项独立条件。
2. 首次只用合成测试项目。保持新项目默认不开放。未经授权时只检查列表、筛选和拒绝访问，不变更生产设置。
3. 本机默认 Web 入口为 http://127.0.0.1:3018/api/mcp 。远程接入时先配置经审核的 HTTPS 入口及 WREN_MCP_PUBLIC_ORIGIN，例如 `https://analysis.example.org`，不带业务路径。配置不会创建域名、签发证书或启动反向代理。更新配置后用 up 使 Compose 重新读取。
4. 通过认证前先在本机核对发现地址。外部入口需另行验证 Web 转发、Host、Origin、授权页、Cookie 和回调地址，不要直接暴露内部 API 监听端口。

```bash
BASE=http://127.0.0.1:3018
curl -fsS --max-time 5 "$BASE/.well-known/oauth-protected-resource/api/mcp"
curl -fsS --max-time 5 "$BASE/.well-known/oauth-authorization-server"
curl -i --max-time 5 -X POST "$BASE/api/mcp" -H 'Content-Type: application/json' -d '{}'
```

检查 resource 指向预期的 /api/mcp，issuer 指向同一授权服务。无令牌请求应收到 401 和认证提示。若收到业务数据，立即停用相关对外入口并排查。远端使用正式 HTTPS 地址重新核对这三项。

## 有授权时的端到端测试

客户端使用 OAuth 授权码与 PKCE S256，范围 mcp。发现文档指向 /api/mcp-oauth/register、/mcp-authorize 和 /api/mcp-oauth/token。由用户亲自选择组织并授权，不在客户端粘贴管理员密码或项目 API 密钥。传输使用 POST 和 JSON-RPC 2.0。已认证的 GET 和 DELETE 返回 405，不能以浏览器打开地址代替握手。

|顺序|工具或操作|核对结果|
|---|---|---|
|1|initialize、tools/list|协商协议，检查可用工具|
|2|list_projects|只有当前用户可访问且已开放的项目|
|3|get_project_metadata，传 projectId|与该项目已发布的可见模型、字段一致|
|4|run_sql，传 projectId 和 sql|用[合成订单查询](../user/QUICK_START.md)对账|
|5|get_run，传 projectId 和 runId|仅获取调用者可访问的任务结果|
|6|ask，传 projectId 和 question|仅在已配置模型并允许产生调用时执行|
|7|关闭测试项目开放并复查|旧客户端不能再读该项目或通过原任务继续取数|

支持的协议版本和工具以 [organization_mcp.py](../../server/organization_mcp.py) 为准，额外的 preview_metric 受实验开关及审批约束。若发现成功但项目为空，依次排查授权组织、开放范围和用户权限。完成测试后恢复原开关并移除客户端授权。对方已经保存的数据须另行处理。
