# 从登录到第一张结果表

**目标**　在新项目中按地区统计三笔订单。只需浏览器和[练习文件 region_orders.csv](../examples/region_orders.csv)，无需外部数据库、样例包或模型额度。下载时保留文件名，确认文件首行为 `order_id,region,amount`，不要保存 GitHub 网页。

## 1. 登录并确认项目

首次自行部署请先完成[安装](../deployment/DEPLOYMENT.md)。同一 /24 网段的用户在浏览器打开启动脚本输出的服务器地址。可用 `bash scripts/ops.sh status` 重新查看。管理员在服务器源码目录的私人终端运行 `bash scripts/ops.sh credentials`，使用本机生成的账号和密码登录，随后修改密码。团队用户向管理员获取自己的账号和入口。

![登录页，可用管理员提供的账号登录](../images/login.png)

检查顶部组织和项目。新建独立的练习项目或请负责人分配空项目。看到已有数据时请切换项目，不要重置。

![空项目首页的继续设置入口](../images/empty.png)

## 2. 导入三行数据

在首页点击「继续设置」，选择「上传 CSV」，点击「继续」。不要在此步骤选择数据库或示例数据。

![选择上传 CSV](../images/connect.png)

选择刚才的文件，核对文件数为 1，点击「导入 1 个文件」。等待成功返回首页，刷新后「建模」里应看到 region_orders 和三个字段。如果没有返回，先检查导入提示和当前项目的数据连接，勿重复提交。

![文件选择和导入操作](../images/csv.png)

## 3. 用 SQL 做第一次对账

未配置默认模型时，首页可以直接运行 SQL。若当前为问答界面，切换到 SQL 模式。将下列语句放入编辑框，选择「运行 SQL」。「只校验」和「查看计划」用于检查语句，不返回业务结果。

![导入后的首页与 SQL 操作](../images/home.png)

```sql
SELECT region, COUNT(*) AS n, SUM(amount) AS total, AVG(amount) AS mean_value
FROM region_orders
GROUP BY region
ORDER BY region
```

|region|n|total|mean_value|
|---|---:|---:|---:|
|East|2|90|45|
|South|1|200|200|

East 的两笔金额为 40、50，South 的一笔为 200。合计 290，按订单平均约 96.67。若得到 122.50，检查是否直接平均了两个地区的均值。若金额无法相加，先检查文件是否含货币符号或文本，再看[建模与排错](USER_GUIDE.md)。

## 4. 在已授权的环境练习提问

[配置推理模型](USER_GUIDE.md#model-configuration)后，选择「返回提问」，输入“各地区有多少笔订单，合计和平均金额分别是多少？”核对分组、SQL、结果和单位。若需要审批，先读计划。继续问“South 比 East 的总额多多少？”预期相差 110。该表没有日期，不能从中推断月度趋势。需要接入真实业务时继续阅读[用户指南](USER_GUIDE.md)。
