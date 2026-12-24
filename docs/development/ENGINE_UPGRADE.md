# Wren 引擎升级评审

## 基线

当前应用依赖 [requirements.lock](../../requirements.lock) 中的 wrenai 0.18.0 和 wren-core-py 0.8.2，同时通过 [scripts/python](../../scripts/python) 优先加载 vendor/wren 的 Python 源码。固定上游提交见[来源说明](../THIRD-PARTY.md)。Classic UI 代码与应用包独立编号。健康页的版本文字无法证明实际加载了新代码。

```bash
./scripts/python - <<'PY'
from importlib import metadata
import wren
print("module", wren.__file__)
for name in ("wrenai", "wren-core-py"):
    print(name, metadata.version(name))
PY
git grep -n -E '0[.]18[.]0|0[.]8[.]2' -- requirements.lock server scripts vendor
```

## 每个候选版本独立评估

1. 冻结基线提交、镜像 ID、旧版快照和题集。取得对应上游基线与候选提交，先比较旧上游与当前 vendor 的差异，再比较两份上游。按文件登记本地改动的目的、测试以及采用上游、保留或重写的决定。
2. 在独立分支更新内置源码、Python 包、原生库的兼容组合与来源声明。核对运行时导入路径、连接器、方言、类型、语义模型、查询结果和错误结构。不要只更新一个版本字符串。
3. 检查 [backup.py](../../scripts/backup.py)。当前备份格式 1 明确校验引擎 0.18.0。新版本必须说明支持的读取范围和转换路径，先用旧镜像恢复旧包，再在副本执行变更。无法读取的快照不得绕过校验。
4. 使用相同的授权、数据快照和预先写好的期望值，对比旧版和候选版。将数据变化、解释口径变化和引擎行为变化分开记录。

|检验对象|对照重点|停止条件|
|---|---|---|
|单表、关系与时间|空值、精度、时区、完整月份、重复键和左连接|漏组、重复金额、日期错位或单位不明|
|五套样例与陌生 CSV|行数、聚合、百分比分母、缺失标签|未解释的结果差异|
|PostgreSQL 与目标实库|驱动加载、标识符、日期函数、只读授权及超时|关键数据库未实测或有不兼容|
|网页、API、MCP|同一身份与发布版本的结果、撤权、审批与下载|入口间发生越权或审批失效|
|运维|启停、取消、耗时、内存峰值、备份恢复和回退|超出批准的容量或恢复目标|

## 决策

记录每个案例的基线、候选、差异、解释、责任人和证据。按 [PRD](../product/PRD.md) 的 EN01、EN02、RL01、RL03 等适用条件审查。缺少关键实库或业务签认时仅保留隔离候选。放行后采用[应用升级流程](../deployment/UPGRADE.md)，出现异常立即停写，按是否有新增写入分别回退。
