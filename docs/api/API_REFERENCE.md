# API 接入与核对

适用于仓库中的 Wren Context UI 服务。地址来自自己的部署，项目 ID 从「API → 接口文档」复制。使用五位显示编号，保留前导零。客户端只向受信目标发送凭据。

## 选择凭据与入口

- 在「API → 项目 API 密钥」为单一项目的应用创建专用密钥。明文只在创建时显示，立即存入密钥管理系统。
- 在「设置 → 组织 → 组织 API 密钥」管理组织级集成。它可以覆盖同组织的多个项目，适用于受控的跨项目管理。各路由仍会单独校验调用权限。
- 「在线调试」可先检查项目健康与发布记录。该检查通过后，还需从真实客户端用专用密钥验证，最后检查「API 历史记录」里的时间、路径和状态。浏览器会话与外部密钥分别验证。

请求头为 `Authorization: Bearer <密钥>`。JSON 请求使用 `Content-Type: application/json`。下表中 P 是五位项目编号，R 是服务返回的任务 id。

|请求|用途与成功条件|
|---|---|
|GET /api/projects|列出调用身份有权访问的项目|
|GET /api/projects/P|核对项目身份及配置范围|
|GET /api/projects/P/health|检查项目健康，区别于整机的 /api/health|
|GET /api/projects/P/lifecycle/releases|核对当前可用的发布版本|
|POST /api/v2/run_sql|只读单条查询，仅接收 projectId 和 sql，SQL 非空且最多 50000 字符，结果列别名必须唯一|
|POST /api/runs|异步任务。传 project_id、mode，ask 配 question，query 配 sql|
|GET /api/runs/R|用原身份查询任务，检查 status、result 及审批状态|

## 可执行练习

先按[CSV 练习](../user/QUICK_START.md)准备独立项目。下面的 Python 3 脚本仅访问本机默认端口，交互输入密钥、不回显、不跟随重定向。使用完毕关闭终端，撤销临时密钥。不要把共享机器上的输出发到公共渠道。

```python
from getpass import getpass
from http.client import HTTPConnection
import json
import time

pid = input("项目编号 ").strip()
if len(pid) != 5 or not pid.isascii() or not pid.isdigit():
    raise SystemExit("项目编号应为五位数字")
headers = {"Authorization": "Bearer " + getpass("项目密钥 "),
           "Content-Type": "application/json"}

def request(path, payload=None):
    c = HTTPConnection("127.0.0.1", 3018, timeout=18)
    try:
        c.request("GET" if payload is None else "POST", path,
                  None if payload is None else json.dumps(payload), headers)
        r = c.getresponse()
        if r.status not in (200, 202):
            raise SystemExit(f"HTTP {r.status}，停止并检查历史记录")
        return r.status, json.loads(r.read())
    finally:
        c.close()

request(f"/api/projects/{pid}/health")
sql = "SELECT region, SUM(amount) AS total FROM region_orders GROUP BY region ORDER BY region"
status, data = request("/api/v2/run_sql", {"projectId": pid, "sql": sql})
if status == 200:
    print(data["records"], "截断", data["truncated"])
else:
    rid = data["id"]
    for _ in range(6):
        time.sleep(2)
        _, task = request("/api/runs/" + rid)
        if task["status"] in ("completed", "failed", "expired", "cancelled"):
            print(task["status"], task.get("result", {}).get("rows") if task["status"] == "completed" else rid)
            break
    else:
        print("保留任务编号，稍后查询", rid)
```

预期 East 为 90，South 为 200。同步接口最多等待任务约 12 秒。200 响应有 id、threadId、records、columns、totalRows 和 truncated。202 响应提供 id、threadId、status 和 Location，后续 GET 使用任务格式，行数据位于 result.rows。不要把截断结果当作全量下载。调用模型前须取得相应授权，问答任务即使 completed 仍需确认 result.review_required 是否要求审批。

## 异常与撤权

|现象|下一步|
|---|---|
|400 或 422|核对字段大小写、SQL、列名、权限范围及执行历史|
|401、403 或资源不可见|检查密钥是否撤销、项目和角色是否匹配。不得自动换成组织密钥扩大权限|
|超时、断线或服务错误|先查历史和已知任务 ID，避免重复提交或重复计费|
|需要轮换|核准新密钥后，先验证同一条只读请求，再更新客户端、撤销旧密钥，确认旧值无法继续读取之前的结果|

实现依据见 [API 路由](../../server/app.py) 与 [API 页面](../../web/src/components/context/ApiTools.tsx)。
