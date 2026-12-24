"""Validation and bounded, result-grounded analysis for conversational queries."""
import hashlib
import json
import math
import re
import time

from . import comparison
from . import storage as store
from .storage import Problem

SAMPLES = {"ecommerce", "supply-chain", "credit-card", "human-resources", "hotel-reviews"}


def enabled(spec):
    return (spec.get("home_mode") or (spec.get("approved_display") or {}).get("analysis_mode")) in ("agent", "interactive")


def scope(project, profile, model):
    binding = [project["id"], project.get("connection_revision"), profile, model.get("revision"),
               model.get("base_url"), model.get("model")]
    return hashlib.sha256(json.dumps(binding).encode()).hexdigest()


def permitted(spec):
    from .jobs import model_config
    model = spec.get("model_config")
    if not model or spec.get("activity_source") != "web":
        return False
    p = store.get("project", spec["project_id"])
    profile = spec.get("model_profile", "default")
    if (not p.get("connection_revision") or p["connection_revision"] != spec.get("connection_revision")
            or p.get("active_release_id") != spec["release_id"]):
        return False
    key = scope(p, profile, model)
    if key != scope(p, profile, model_config(profile)):
        return False
    if p.get("setup_source") == "sample" and p.get("sample_dataset") in SAMPLES and p.get("data_source") == "duckdb":
        return p["sample_dataset"] == spec.get("sample_dataset")
    return p.get("analysis_grant") == key


def credit_ratio(spec):
    return spec.get("sample_dataset") == "credit-card" and re.search(
        r"(?:信用)?额度(?:使用|利用|占用)率|credit (?:limit )?utili[sz]ation", spec["question"], re.I)


def clarify(spec):
    q = spec["question"]
    if "用户澄清：" in q or "用户选择跳过澄清" in q:
        return
    if credit_ratio(spec) and not re.search(r"正向|净额|按顾客先|总额除以|总额\s*[/÷]|余额|amount\s*>", q):
        return ("如何计算额度使用率？样例没有账单余额。下列选项按所选期间累计交易额计算，可能超过 100%。"
                "未指定时间时使用全量数据，交易频率按每位顾客交易笔数计算。750+ 含 750，580- 含 580。",
                [{"label":"顾客级平均（正向交易）","description":"每人正向交易额除以全部卡片额度，再按组平均。"},
                 {"label":"顾客级平均（净额）","description":"负数抵扣正数，先按人计算再平均。"},
                 {"label":"按组汇总（正向交易）","description":"组内正向交易额之和除以组内总额度。"}])
    if re.search(r"平均客单价|客单价", q) and re.search("按人还是按单|口径不确定", q):
        return ("如何选择金额的分母？", [{"label":"按订单平均"},{"label":"按顾客平均"}])


def guidance(spec):
    text = (
        " 散点图返回两个连续数值列；直方图返回原始数值列，不自行分箱。对比较、趋势、排名问题返回 presentation。指标名注明单位，百分数必须在最终一步乘100并以 % 结尾。"
        "先明确实体粒度、分母、金额正负、有效时间和缺失值处理。月份含年份，区间左闭右开。"
        "有实质歧义且项目未定义时必须返回 clarification 和带口径说明的 clarification_options。"
        "澄清后的用户选择优先于默认口径。涉及两个一对多明细时必须先分别聚合再关联。"
        "保留比较所需分组，避免把交易笔数、百分率与人数混为同一量纲。")
    if credit_ratio(spec):
        text += (
            " 该样例无账单余额，不能推算时点负债。若用户要求时点实际占用返回 error。"
            "未指定时段取全期。750+ 表示 credit_score >= 750，580- 表示 credit_score <= 580，明确不含时按用户要求。"
            "从 users 出发。交易和额度分别在两个独立 CTE 内按 client_id 预聚合，再 LEFT JOIN users.id。"
            "交易笔数统计全部交易，正向金额用 SUM(CASE WHEN amount>0 THEN amount ELSE 0 END)，"
            "净额选项才用 SUM(amount)。总额度 SUM(credit_limit) 包括所有卡。无交易按0，非正额度不参与比率。"
            "顾客级平均用 AVG(每人金额/NULLIF(每人额度,0))*100，组汇总用 SUM(金额)/NULLIF(SUM(额度),0)*100。"
            "频率和比率为图表指标，同时在表中给出总人数。summary 注明累计代理口径和时间范围。")
    return text + comparison.prompt(spec)


def parse_query(sql, source):
    from sqlglot import parse_one
    from .sources import dialect
    from wren.mdl.cte_rewriter import get_sqlglot_dialect
    from wren.model.data_source import DataSource
    return parse_one(sql, dialect=get_sqlglot_dialect(DataSource(dialect(source)))) if source else parse_one(sql)


def check_grain(tree, relationships):
    """Avoid counting a parent measure once per child or multiplying two details."""
    from sqlglot import exp
    edges = set()
    for rel in relationships:
        pair = rel.get("models", [])
        kind = str(rel.get("joinType","")).upper()
        if len(pair) == 2 and kind in ("ONE_TO_MANY", "MANY_TO_ONE"):
            a,b = (x.lower() for x in pair)
            edges.add((a,b) if kind == "ONE_TO_MANY" else (b,a))
    for node in tree.find_all(exp.Select):
        if not node.args.get("joins"):
            continue
        physical = {t.alias_or_name.lower():t.name.lower() for t in node.find_all(exp.Table)
                    if t.find_ancestor(exp.Select) is node and t.name.lower() not in
                    {cte.alias.lower() for cte in tree.find_all(exp.CTE)}}
        if len(physical)<2:
            continue
        for parent,child in edges:
            if parent not in physical.values() or child not in physical.values():
                continue
            for measure in node.find_all(exp.Sum):
                if measure.find_ancestor(exp.Select) is not node or not isinstance(measure.this,exp.Column):
                    continue
                field = measure.this
                if physical.get(field.table.lower()) == parent:
                    raise Problem(f"{parent} 的金额或数量被 {child} 明细重复关联，请先按关联键聚合明细再汇总。")


def validate(sql, spec):
    """Detect high-confidence aggregation errors before the existing read-only planner."""
    from sqlglot import parse_one, exp
    tree = parse_query(sql,spec.get("source"))
    comparison.check_plan(tree,spec)
    if spec.get("root") and tree.find(exp.Join):
        from pathlib import Path
        manifest = json.loads((Path(spec["root"])/"target/mdl.json").read_text())
        check_grain(tree, manifest.get("relationships", []))
    for node in tree.find_all(exp.Select):
        joins = node.args.get("joins", [])
        if any(not (j.args.get("on") or j.args.get("using") or j.args.get("kind") == "CROSS"
                    or j.args.get("method") == "NATURAL") for j in joins):
            raise Problem("缺少关联条件，请明确 JOIN 键。")
        for col in node.expressions:
            if "%" in col.alias and col.find(exp.Div) and not any(
                    lit.name in ("100", "100.0", "100.00") for lit in col.find_all(exp.Literal)):
                raise Problem("百分比列请直接在最终表达式转为百分数（乘 100），不要重复缩放。")
            if col.find(exp.Avg) and col.find(exp.Round) and any(
                    a.this.find(exp.Round) for a in col.find_all(exp.Avg)):
                raise Problem("均值计算前不要舍入，保留精度到最终输出。")
    if spec.get("time_ranges") and len(spec["time_ranges"]) == 1:
        bounds = spec["time_ranges"][0]
        start, end = (bounds[k][:10] for k in ("start_inclusive","end_exclusive"))
        if start in sql and re.search(r"<=\s*(?:DATE\s*)?['\"]"+re.escape(end), sql, re.I):
            raise Problem("时间区间结束日期需用小于，不包含下一期。")
    if not credit_ratio(spec):
        return
    q = spec["question"]
    canonical = tree.sql().lower().replace('"', '').replace(" ", "")
    if not re.search("不含|不包括|严格小于|低于|小于580", q):
        for label, check in (("580-", "credit_score<=580"),("750+", "credit_score>=750")):
            if label in q and check not in canonical:
                raise Problem("请使用含边界的 "+check)
    for node in tree.find_all(exp.Select):
        tables = {t.name.lower() for t in node.find_all(exp.Table) if t.find_ancestor(exp.Select) is node}
        if {"cards","transactions"} <= tables and node.find(exp.Sum):
            raise Problem("卡额度会被逐笔重复计算，请按顾客分别汇总卡和交易后再关联。")
    if "交易频率" in q and "正向" in q and re.search(r"where(?:[a-z_]+\.)?amount>0",canonical):
        raise Problem("保留所有交易计算笔数，仅对金额做正向条件求和。")
    if "正向" in q and not re.search(r"amount>0|greatest\([^,]*amount,0", canonical):
        raise Problem("用条件求和仅累计正向金额，不要剔除交易笔数。")
    if "顾客级平均" in q and not any(a.find(exp.Div) for a in tree.find_all(exp.Avg)):
        raise Problem("请直接用 AVG(顾客金额 / NULLIF(顾客总额度,0)) 计算顾客级平均。")
    if "按组汇总" in q and not any(a.left.find(exp.Sum) and a.right.find(exp.Sum) for a in tree.find_all(exp.Div)):
        raise Problem("请按组求金额总和与额度总和的比值。")
    if not any("%" in col.alias for col in tree.expressions):
        raise Problem("使用率请转换为百分数，列名含 %。")


def number(value):
    try:
        n = float(value)
        if math.isfinite(n) and abs(n) <= 9007199254740991:
            return n
    except (TypeError, ValueError, OverflowError):
        pass


def fmt(value):
    if 0 < abs(value) < 0.01:
        return f"{value:.4g}"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def assess(data, question, spec=None):
    cols, rows = data["columns"], data["rows"]
    names = [col["name"] for col in cols]
    notes, facts, signals = [], [], []
    chart = data.get("presentation") or {}
    if data.get("truncated"):
        return [], ["结果已截断，请缩小范围或先分组汇总后再比较。"], []
    numeric = [i for i,c in enumerate(cols) if c["type"].lower().startswith(
        ("int","uint","float","double","decimal")) and not re.search(
        r"编号|编码|代码|(?:^|[^a-z])id(?:$|[^a-z])|卡号|电话|手机号|邮编|^mcc$|^年份$|^year$|月份|排名|^rank$",names[i],re.I)]
    dims = [i for i in range(len(cols)) if i not in numeric]
    issue = comparison.layout(data,spec or {"question":question},dims,numeric)
    if issue:
        data["incomplete"] = True
        return [], [issue], []
    if not rows:
        return ["当前条件下没有记录。"], ["检查筛选范围、日期和关联条件。"], []
    separate = comparison.separate_breakdowns(data, spec or {}, dims, numeric)
    if separate is not None:
        return separate
    if len(dims)==2 and numeric and (chart or re.search("比较|对比|差异|各组|分组|趋势|compare|differ",question,re.I)):
        return comparison.compare(data,dims,numeric)
    if len(dims)>2:
        return [], ["当前包含多个分组维度，请固定部分条件后再比较。"], []
    if chart.get("dimension") in names:
        dim = names.index(chart["dimension"])
        numeric = [i for i in numeric if i != dim]
    elif len(dims) == 1:
        dim = dims[0]
    elif len(rows) == 1 and not dims:
        dim = None
    else:
        return [], notes, []
    if dim is not None and (any(r[dim] is None for r in rows) or len({str(r[dim]) for r in rows}) != len(rows)):
        return [], ["分组有缺失或重复，请核对统计粒度。"], []
    preferred = chart.get("measures", [])
    numeric.sort(key=lambda i:(names[i] not in preferred, bool(re.search("人数|顾客数|客户数|customer_count",names[i]))))
    core = [i for i in numeric if not re.search("人数|顾客数|客户数|customer_count",names[i])]
    if len(core)>=2 and not re.search("人数|顾客数|客户数|多少人", question):
        numeric=core
    for i in numeric[:4]:
        name = names[i].replace("_%","（%）").replace("_笔","（笔）")
        pct = re.search("[%％]|_pct$", name, re.I)
        suffix = "%" if pct else ""
        vals = [number(row[i]) for row in rows]
        if None in vals:
            notes.append(f"{name} 存在缺失或超出安全精度的值，未作比较。")
            continue
        if len(rows) == 1:
            facts.append(f"{name}为 {fmt(vals[0])}{suffix}。")
            signals.append({"kind":"value","value":vals[0]})
            continue
        lo, hi = min(range(len(vals)),key=vals.__getitem__), max(range(len(vals)),key=vals.__getitem__)
        a, b = vals[hi], vals[lo]
        high, low = str(rows[hi][dim])[:80], str(rows[lo][dim])[:80]
        delta = a-b
        if not delta:
            fact = f"各组{name}相同，均为 {fmt(a)}{suffix}。"
        elif len(rows) == 2:
            gap = f"{fmt(delta)} 个百分点" if pct else fmt(delta)
            relative = (f"，约为其 {a/b:.2f} 倍" if pct else f"，高出 {delta/b*100:.2f}%") if b>0 else ""
            fact = f"{name}，{high} 为 {fmt(a)}{suffix}，比 {low} 的 {fmt(b)}{suffix} 高 {gap}{relative}。"
        else:
            fact = f"{name}在返回结果中最高为 {high}（{fmt(a)}{suffix}），最低为 {low}（{fmt(b)}{suffix}）。"
        facts.append(fact)
        signals.append({"kind":"percentage" if pct else "measure","min":b,"max":a,"gap":round(delta,6),
                        "higher_group":hi if len(rows)==2 and delta else None})
    return facts, notes, signals


def aggregate_only(data, source=None):
    # Only direct aggregate outputs or arithmetic on aggregates may leave the server.
    from sqlglot import exp
    stmt = parse_query(data.get("submitted_sql") or data["sql"],source)
    if not isinstance(stmt, exp.Select) or stmt.find(exp.Window) or stmt.find(exp.Star) and not stmt.find(exp.Count):
        return False
    for group in stmt.find_all(exp.Group):
        if any(re.search(r"(?:^|[^a-z])id(?:$|[^a-z])|phone|email|账号|姓名|卡号|电话|证件", col.name, re.I)
               for col in group.find_all(exp.Column) if group.parent is stmt):
            return False
    values = []
    for index, (col, field) in enumerate(zip(stmt.expressions, data["columns"])):
        # A calendar grouping key is never a summary signal. Only exempt a
        # verified grouped date expression, not arbitrary numeric columns.
        if index in data.get("matrix",{}).get("dimensions",[]):
            expr = col.this if isinstance(col, exp.Alias) else col
            group = stmt.args.get("group")
            if group and isinstance(expr,(exp.Extract,exp.Year,exp.Month)) and any(
                g == expr or (isinstance(g,exp.Literal) and g.name==str(index+1))
                or (isinstance(g,exp.Column) and g.name==field["name"]) for g in group.expressions):
                continue
        if not field["type"].lower().startswith(("int","uint","float","double","decimal")):
            continue
        aggs = list(col.find_all(exp.AggFunc))
        if not aggs or not all(isinstance(a, (exp.Sum, exp.Count, exp.Avg)) for a in aggs):
            return False
        if any(not c.find_ancestor(exp.AggFunc) or re.search(
                r"(?:^|[^a-z])id(?:$|[^a-z])|phone|card_number|token|password|email|姓名|电话|证件|账号|卡号",c.name,re.I)
               and not c.find_ancestor(exp.Count) for c in col.find_all(exp.Column)):
            return False
        values.append(field)
    return bool(values) and len(stmt.expressions) == len(data["columns"])


def interpret(signals, model, call, usage, seconds):
    # The model selects verifiable comparisons and next analyses, never writes numbers into the answer.
    directions = {
        "distribution":"检查分布和中位数，判断少数极端值是否影响整体表现。",
        "period":"按相同时间窗口复核差异，判断结果是否稳定。",
        "base":"对照各组样本量和有效分母，检查比例是否受小样本影响。",
        "segment":"继续细分群体，查看差异主要集中在哪些分组。"}
    payload = {"metrics":signals,"directions":directions}
    messages = [{"role":"system","content":(
        "你是数据分析师。仅依据传入的匿名汇总判断哪些指标差异值得优先解释。"
        "如果只有一个指标，order 必须为 [0]，direction 仍须返回一个键。"
        "对照各指标 higher_group 是否一致。选一个最值得核实的因素，给出一条具体的中文核查建议，放在 check 字段。"
        "check 只写下一步要核实的问题，不写数字、代码、网址、指标编号或推测性结论。"
        "不要跨单位比较绝对数。返回 JSON {\"order\":[从0开始的指标序号],"
        "\"direction\":\"一个最相关的directions键\"}。优先比例和相对差异，不猜测原因。")},
        {"role":"user","content":json.dumps(payload,ensure_ascii=False,allow_nan=False)}]
    meter = {}
    config = dict(model, timeout_seconds=seconds)
    config.pop("effort",None)
    try:
        reply = call(config,messages,meter)
    finally:
        for key,value in meter.items():
            usage[key] = usage.get(key,0) + value
    order = reply["order"]
    if not isinstance(order,list) or not order or not all(type(i) is int and 0<=i<len(signals) for i in order):
        raise ValueError("invalid metric list")
    direction = directions[reply["direction"]]
    check = reply.get("check")
    if isinstance(check,str) and re.fullmatch(r"[\u4e00-\u9fff，、（）？。]{10,80}",check) and re.search("核对|核实|检查|是否|比较|确认",check):
        direction = check
    return list(dict.fromkeys(order+list(range(len(signals))))), direction


def enrich(spec, data, call, usage):
    question = spec["question"]
    facts, notes, signals = assess(data, question, spec)
    if len(data["rows"]) == 2 and len(signals) >= 2:
        first, second = signals[:2]
        if (first.get("higher_group") is not None and second.get("higher_group") is not None
                and first["higher_group"] != second["higher_group"]):
            notes.append("两项指标的组间差异方向相反，不能仅凭一项推断另一项。")
    if credit_ratio(spec):
        notes.append("累计交易额与总额度之比可能超过 100%，无法据此判断某一时点的未还余额或信用风险。")
    insight = {"facts":facts, "notes":notes, "method":"local"}
    data["analysis"] = insight
    if data.get("independent_groups"):
        data["followups"] = ["沿用原筛选条件，分别计算每个维度内各类别的占比，列出各自的分母。",
                             "核对每个维度的空值和未匹配记录，解释各维度样本量是否一致。"]
        return
    if facts and len(data["rows"])>1 and not data.get("followups"):
        data["followups"] = ["沿用刚才的统计口径，各组样本量和缺失值有多少？",
                             "比较刚才各组的平均值和中位数，是否存在极端值？"]
    if not signals or data.get("truncated"):
        return
    try:
        if not permitted(spec) or not aggregate_only(data,spec.get("source")):
            return
        remaining = spec["analysis_deadline"] - time.monotonic()
        if remaining < 6:
            return
        order, direction = interpret(signals,spec["model_config"],call,usage,min(10,remaining/3))
        insight.update(method="model",facts=[facts[i] for i in order], direction=direction)
    except Exception as exc:
        insight["reason"]=exc.code if isinstance(exc,Problem) else "invalid_analysis"
        # Optional interpretation must not discard a successful database result.
        insight["method"]="fallback"
