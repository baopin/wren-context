"""Bounded, single-model analysis. Client selects fields, never supplies SQL."""
import datetime as dt
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
from zoneinfo import ZoneInfo

from . import exploration
from .storage import DATA, Problem

_KEY = secrets.token_bytes(32)
VERSION = 1


def enabled(project):
    scope = os.getenv("WREN_FIRST_VALUE", "").split(",")
    # A sample-only rollout cannot follow a project onto a customer database.
    sample = project.get("sample_dataset") and ("sample:" + project["id"]) in scope
    return bool("*" in scope or project["id"] in scope or sample) and not (DATA / "first-value.off").exists()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def signed(actor, project, caps, plan, expiry, nonce):
    binding = [VERSION, actor["id"], actor.get("role"), caps, project["id"],
               project.get("connection_revision"), project["active_release_id"],
               project.get("timezone"), project["data_source"], plan, expiry, nonce]
    return hmac.digest(_KEY, digest(binding).encode(), "sha256").hex()


def approval(actor, project, caps, plan, ticket=None):
    if ticket is None:
        expires, nonce = int(time.time()) + 600, secrets.token_hex(16)
        return dict(expires=expires, nonce=nonce, signature=signed(actor, project, caps, plan, expires, nonce))
    if isinstance(ticket, dict):
        exp, nonce, sig = (ticket.get(x) for x in ("expires", "nonce", "signature"))
        if (type(exp) is int and time.time() < exp and isinstance(nonce, str) and len(nonce) == 32
                and isinstance(sig, str) and re.fullmatch("[a-f0-9]{64}", sig)
                and hmac.compare_digest(sig, signed(actor, project, caps, plan, exp, nonce))):
            return "first:" + nonce
    raise Problem("审核已失效或范围有变，请重新预览。", 409)


def periods(month, watermark, timezone):
    try:
        start = dt.date.fromisoformat(month + "-01")
        prior = (start - dt.timedelta(days=1)).replace(day=1)
        end = (start + dt.timedelta(days=32)).replace(day=1)
        through = dt.date.fromisoformat(watermark)
        today = dt.datetime.now(ZoneInfo(timezone)).date()
    except (ValueError, TypeError, KeyError, OverflowError):
        raise Problem("请确认项目时区、对比月份及数据已完整同步到哪一天。")
    if end > today or through < end - dt.timedelta(days=1) or through > today:
        raise Problem("不能将未完整的月份与整月比较。请选择已完成同步的月份，或改用分组比较。")
    return [str(prior), str(start), str(end)]


def make_plan(project, root, options, *, governed=False):
    from .runtime import check_sql
    from .sources import dialect
    from .analysis import parse_query
    from wren.model.data_source import DataSource
    from wren.mdl.cte_rewriter import get_sqlglot_dialect
    if not isinstance(options, dict) or any(not isinstance(v, str) or len(v)>250 for v in options.values()):
        raise Problem("请重新选择分析条件。")
    allowed = {"model","dimension","metric","kind","month","watermark","time","flag","positive","negative","excluded","filter","expected","second"}
    if governed:
        allowed.update(("where_field","where_value","deduct","paired","top"))
    if set(options) - allowed:
        raise Problem("当前只支持单表。跨表需确认关联键、方向和基数，请先选一个已发布模型。")
    manifest, models, _ = exploration.snapshot(str(root), project.get("connection_revision"), project["active_release_id"])
    model = models.get(options.get("model"))
    if not model:
        raise Problem("模型不可用，请重新选择。",409)

    def field(key, role):
        name = options.get(key)
        if not name or not any(f["name"] == name for f in model[role]):
            raise Problem("请明确选择已发布字段。定义有分歧时请先确认口径。")
        return f'"{name}"'

    def literal(key):
        text = options.get(key,"").strip()
        if not re.fullmatch(r"[\w .()/-]{1,60}", text):
            raise Problem("请确认标签值，仅支持短文本、数字及常用分隔符。")
        return "'" + text + "'"

    kind = options.get("kind")
    group = field("dimension", "dims")
    axes = [group]
    if options.get("second"):
        other = field("second", "dims")
        if group == other:
            raise Problem("请选择两个不同的分组字段。")
        axes.append(other)
    expected = list(dict.fromkeys(x.strip() for x in options.get("expected","").split("|") if x.strip()))
    if len(expected)>20:
        raise Problem("最多检查 20 个预期分组。")
    by = ", ".join(axes)
    columns = [by]
    condition = ""
    scope = f'{model["label"]} · 按 {by} 分组 · 单表记录粒度'
    if kind=="period":
        date = field("time","times")
        tz = project.get("timezone")
        if not tz:
            raise Problem("请先确认项目时区，不能推断完整周期。")
        start, mid, end = periods(options.get("month"), options.get("watermark"), tz)
        # Only use the native date/calendar agreed to by the reviewer.
        typ = next(c["type"] for m in manifest["models"] if m["name"] == model["name"]
                   for c in m["columns"] if c["name"] == options["time"])
        if typ.lower() not in ("date","datetime","timestamp"):
            raise Problem("该时间列需先统一到项目业务日期。")
        condition = f" WHERE {date} >= DATE '{start}' AND {date} < DATE '{end}'"
        columns += [f"SUM(CASE WHEN {date} < DATE '{mid}' THEN 1 ELSE 0 END) AS previous_n",
                    f"SUM(CASE WHEN {date} >= DATE '{mid}' THEN 1 ELSE 0 END) AS current_n"]
        scope += f" · {date} 按已确认的 {tz} 业务日历，[{start}, {mid}) 与 [{mid}, {end})，同步至 {options['watermark']}。仅统计记录数，空日期不参与。"
        question = f"{by} 各组对两个完整月的记录数变化贡献多少？"
    elif kind=="mean" or (governed and kind=="sum"):
        metric = field("metric","metrics")
        value = metric
        from .first_checks import rules
        required=rules(root, model["name"],options["metric"])
        if required:
            key,value_to_exclude=required
            if key not in model["fields"] or (options.get("filter") and
                    (options["filter"],options.get("excluded"))!=required):
                raise Problem("过滤范围与已发布指标口径冲突，请先确认定义。")
            value=f"""CASE WHEN "{key}" <> '{value_to_exclude}' THEN {metric} END"""
            scope+=f" · 按已发布规则排除 {key} 为空或等于 {value_to_exclude} 的记录"
        elif options.get("filter"):
            flag, exclude = field("filter","dims"), literal("excluded")
            value = f"CASE WHEN {flag} IS NULL OR {flag} <> {exclude} THEN {metric} END"
            scope += f" · 排除 {flag} = {exclude}，保留空分类"
        if kind=="sum" and options.get("deduct"):
            offset=field("deduct","metrics")
            if offset==metric:
                raise Problem("扣减项不能与原指标相同。")
            value=f"({value} - {offset})"
            scope+=f" · 逐行扣除 {offset}，任一项为空时不计。须确认同粒度、同单位及同周期。"
        aggregate,label=("SUM","总额") if kind=="sum" else ("AVG","均值")
        columns += ["COUNT(*) AS total_n",f"COUNT({metric}) AS nonnull_n",
                    f"COUNT({value}) AS valid_n",f"{aggregate}({value}) AS {kind}_value"]
        scope += f" · {metric} 按有效记录计算{label}，单位沿用原字段。不推断业务收入或实体数。"
        question = f"按 {by} 比较 {metric} 的{label}和有效样本量，有哪些差异？"
    elif kind=="rate":
        flag = field("flag","dims")
        yes, no = literal("positive"), literal("negative")
        if yes == no:
            raise Problem("命中与未命中标签不能相同。")
        columns += ["COUNT(*) AS total_n", f"SUM(CASE WHEN {flag} IN ({yes},{no}) THEN 1 ELSE 0 END) AS labeled_n",
                    f"SUM(CASE WHEN {flag} = {yes} THEN 1 ELSE 0 END) AS hits"]
        scope += f" · {flag} 命中 {yes}、未命中 {no}，其余为未知。合并命中率按命中数之和除以已标注数之和，各组等权平均仅计有标注的组。另列全量占比。"
        question = f"按 {by} 比较 {flag} 的命中率，未知标签有多少？"
        if governed and options.get("paired"):
            metric=field("paired","metrics")
            from .first_checks import rules
            if rules(root,model["name"],options["paired"]):
                raise Problem("数值字段另有排除规则，请分别核实两个分母。")
            columns.extend([f"COUNT({metric}) AS measure_n",f"AVG({metric}) AS measure_mean"])
            scope+=f" · 另按全部非空 {metric} 求均值，不以标签筛选。"
            question=f"按 {by} 比较 {metric} 的均值与 {flag} 的命中率。"
    elif kind=="count":
        columns.append("COUNT(*) AS total_n")
        scope += " · 每行计一次，含空分组。"
        question = f"按 {by} 查看样本分布，哪些组值得进一步核查？"
    else:
        raise Problem("请选择可执行的单表任务。")
    if governed and options.get("where_field"):
        predicate=field("where_field","dims")+" = "+literal("where_value")
        condition+=(" AND " if condition else " WHERE ")+predicate
        scope+=" · 限定 "+predicate
    raw = f'SELECT {", ".join(columns)} FROM "{model["name"]}"{condition} GROUP BY {by} ORDER BY {by}'
    if options.get("top"):
        if kind!="rate" or options["top"]!="10":
            raise Problem("此处仅支持按记录数取前十组。")
        raw=raw.rsplit(" ORDER BY ",1)[0]+f" ORDER BY COUNT(*) DESC, {by} LIMIT 10"
        scope+=" · 仅按记录数取前十组，不能推断完整范围。"
    target = get_sqlglot_dialect(DataSource(dialect(project["data_source"])))
    sql = parse_query(raw, "duckdb").sql(dialect=target)
    check_sql(sql, project["data_source"], manifest)
    return dict(kind=kind, axes=len(axes), expected=expected, question=question, sql=sql,
                scope=scope, options_hash=digest(options), version=VERSION)


def fmt(x):
    return f"{x:,.4f}".rstrip("0").rstrip(".")


def report(plan, data):
    rows = data["rows"]
    kind, n = plan["kind"], plan["axes"]
    # Some drivers return aggregate counts as decimal strings (e.g. DuckDB SUM).
    # Never coerce dimensions, measurements or missing counts to zero.
    from decimal import Decimal, InvalidOperation
    width = {"period":2, "mean":3, "sum":3, "rate":3, "count":1}[kind]
    expected_width = n + width + int(kind in ("mean","sum"))
    paired=kind=="rate" and bool(plan.get("selection",{}).get("paired"))
    if paired:
        expected_width+=2
    if len(data["columns"]) != expected_width or any(len(r)!=expected_width for r in rows):
        raise Problem("结果列与已审批计划不一致，请重新预览。")
    for row in rows:
        for i in range(n, n+width):
            if type(row[i]) is int and row[i] >= 0:
                continue
            try:
                count = Decimal(str(row[i]))
                if not count.is_finite() or count < 0 or count != count.to_integral_value():
                    raise ValueError
                row[i] = int(count)
            except (InvalidOperation, ValueError):
                raise Problem("查询返回的计数无效，请核对分组和数据类型。")
        if kind in ("rate","mean","sum") and not row[n]>=row[n+1]>=row[n+2]:
            raise Problem("有效数、分母与总记录数无法对账，停止比较。")
        if paired:
            try:
                count=Decimal(str(row[n+3]))
                if not (count.is_finite() and count==count.to_integral_value() and 0<=count<=row[n]):
                    raise ValueError
                row[n+3]=int(count)
                if not (math.isfinite(float(row[n+4])) if count else row[n+4] is None):
                    raise ValueError
            except (InvalidOperation,TypeError,ValueError,OverflowError):
                raise Problem("附加数值的均值与分母不一致。")
        if kind in ("mean","sum"):
            try:
                ok = math.isfinite(float(row[n+3])) if row[n+2] else row[n+3] is None
            except (ValueError, TypeError, OverflowError):
                ok = False
            if not ok:
                raise Problem("汇总值与有效样本不一致，请核实原始值。")
    names = ["分组","子分组"][:n]
    keys = [tuple(r[:n]) for r in rows]
    notes, facts = [], []
    if data.get("truncated"):
        notes.append("结果被截断，请缩小范围后再作完整比较。")
    if len(set(keys)) != len(keys):
        notes.append("分组存在重复，请核对统计粒度。")
    if not rows:
        notes.append("范围内无记录，不能把无记录视为零。")
    missing = set(plan["expected"]) - {str(k[0]) for k in keys if k[0] is not None}
    if missing:
        notes.append("缺少预期分组：" + "、".join(sorted(missing)))
    if n==2:
        combinations = {(a,b) for a in {k[0] for k in keys} for b in {k[1] for k in keys}} if len(keys)<=100 else None
        if combinations is None:
            notes.append("分组较多，尚未核对全部组合。")
        elif combinations-set(keys):
            gap = sorted(str(k) for k in combinations-set(keys))
            notes.append(f"缺少 {len(gap)} 个组合："+"、".join(gap[:5])+"。缺失不按零计算。")
    if re.search("city|region|城市|地区",plan["scope"],re.I) and any(
            str(a).upper() in {"ONLINE","WEB","线上","网络"} for k in keys for a in k):
        notes.append("地域字段混有渠道值。保留原始分组，核对分类后再比较。")
    incomplete = bool(notes)
    def label(r):
        return " / ".join("未分类" if a is None else str(a) for a in r[:n])
    direction = "核查分组定义、数据范围和来源覆盖。"
    def append(name, values):
        data["columns"].append(dict(name=name,display_name=name,type="double",id="c"+str(len(data["columns"]))))
        for r,v in zip(rows,values):
            r.append(v)
    if kind=="period":
        names += ["上月记录数","本月记录数"]
        changes = [int(r[n+1])-int(r[n]) for r in rows]
        total = sum(changes)
        prev = sum(r[n] for r in rows)
        append("变化量",changes)
        append("净变化贡献 (%)",[round(x*100/total,5) if total and not incomplete else None for x in changes])
        if not incomplete:
            change = ("减少" if total<0 else "增加")+str(abs(total)) if total else "持平"
            facts.append(f"记录数从 {prev} 到 {prev+total}，合计{change}。")
            if total:
                top = max(rows,key=lambda r:r[-1])
                facts.append(f"{label(top)} 变化 {top[-2]:+}，占净变化 {fmt(top[-1])}%。负贡献表示抵消。")
            else:
                notes.append("总变化为零，不计算贡献比例。")
            direction = "核查数据同步、样本组成和业务量。贡献分解不能证明原因。"
    elif kind=="sum":
        names += ["总记录数","原始非空数","有效样本数","总额"]
        omitted=sum(r[n]-r[n+2] for r in rows)
        if omitted:
            notes.append(f"{omitted} 条记录因空值或排除条件未参与计算。")
        if not incomplete:
            from decimal import Decimal
            values=[Decimal(str(r[n+3])) for r in rows if r[n+2]]
            facts.append(f"各组有效记录合计 {sum(values)}。" if values else "没有有效记录，无法计算总额。")
    elif kind=="mean":
        names += ["总记录数","原始非空数","有效样本数","均值"]
        valid = [r for r in rows if r[n+2] and r[n+3] is not None and math.isfinite(float(r[n+3]))]
        excluded = sum(r[n+1]-r[n+2] for r in rows)
        if excluded:
            notes.append(f"业务规则共排除 {excluded} 条非空值。原始非空数与有效样本数分列。")
        if len(valid)<len(rows):
            notes.append("无有效样本的组均值不可计算，不参与排名。")
        if valid and min(r[n+2] for r in valid)<5:
            notes.append("部分组有效样本不足 5 条，仅描述本次观察，不能推断长期表现。")
        if not incomplete and len(valid)==len(rows) and len(valid)>=2:
            lo, hi = (fn(valid,key=lambda x:float(x[n+3])) for fn in (min,max))
            if float(lo[n+3]) == float(hi[n+3]):
                facts.append("有有效样本的各组均值相同，当前指标没有显示组间差异。")
                direction="检查样本量或改用其他有区分度的指标。"
            else:
                facts.append(f"本次观察中，{label(hi)} 均值为 {fmt(float(hi[n+3]))}（{hi[n+2]} 条），{label(lo)} 为 {fmt(float(lo[n+3]))}（{lo[n+2]} 条）。")
                facts.append(f"两组均值相差 {fmt(float(hi[n+3])-float(lo[n+3]))}，单位与原字段一致。")
                direction="核对采集条件和样本分布，扩大样本后再决定是否跟进。"
        elif not incomplete:
            notes.append("请先核实缺失或被排除的分组，再比较均值。" if len(valid)<len(rows) else "可比较的有效分组不足两个。")
    elif kind=="rate":
        names += ["总记录数","已标注数","命中数"]
        if paired:
            names+=["均值样本数",f"{plan['selection']['paired']} 均值（{plan['unit']}）"]
            notes.append("均值按数值非空记录计算。已标注命中率按有明确标签的记录计算。")
        append("未知数",[r[n]-r[n+1] for r in rows])
        append("已标注命中率 (%)",[100*r[n+2]/r[n+1] if r[n+1] else None for r in rows])
        append("全量命中占比 (%)",[100*r[n+2]/r[n] if r[n] else None for r in rows])
        notes.append("未知标签不视为未命中。分母为零时不可计算。")
        if rows and not incomplete:
            total, labeled, hits = (sum(r[i] for r in rows) for i in range(n,n+3))
            rates = [r[-2] for r in rows if r[-2] is not None]
            if labeled:
                pooled, equal = 100*hits/labeled, math.fsum(rates)/len(rates)
                facts.append(f"已标注记录合并命中率 {pooled:.2f}%（{hits}/{labeled}），各组命中率等权平均 {equal:.2f}%（{len(rates)} 个有标注的组）。")
                if len(rates)<len(rows):
                    notes.append(f"{len(rows)-len(rates)} 个组没有已标注记录，未计入等权平均。")
                direction="判断整体水平看合并命中率，比较典型分组看等权平均。请核对各组标注覆盖率。"
            else:
                notes.append("没有已标注记录，合并命中率与各组等权平均均不可计算。")
            if total:
                facts.append(f"全量命中占比 {100*hits/total:.2f}%（{hits}/{total}），未知 {total-labeled} 条。")
    else:
        names += ["记录数"]
        if not incomplete:
            facts.append(f"共 {len(rows)} 个分组，合计 {sum(r[n] for r in rows)} 条记录。")
    for col,name in zip(data["columns"],names):
        col.update(name=name,display_name=name)
    if plan.get("unit") and kind in ("sum","mean"):
        names[n+3]+=f"（{plan['unit']}）"
        data["columns"][n+3].update(name=names[n+3],display_name=names[n+3])
    indexes={"count":[n],"mean":[n+3],"sum":[n+3],"period":[n+2],"rate":[n+4,n+5]}[kind]
    if paired:
        indexes=[n+4,n+6]
    if not incomplete and rows and all(any(r[i] is not None for r in rows) for i in indexes):
        data["presentation"]=dict(kind="bar",dimension=names[0],measures=[data["columns"][i]["name"] for i in indexes])
        if n==2:
            data["matrix"]=dict(dimensions=[0,1],metrics=indexes)
    if incomplete:
        data.pop("presentation", None)
        data.pop("matrix", None)
    data.update(answer=plan["scope"],incomplete=incomplete,
                analysis=dict(notes=notes,facts=facts,method="local",direction=direction))
