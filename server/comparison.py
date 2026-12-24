"""Conservative comparison of grouped results, independent of the database driver."""
import re
from itertools import product

from .storage import Problem


def categories(spec):
    if spec.get("sample_dataset") != "credit-card":
        return []
    return [(code, label) for code, label, pattern in (
        (5311, "Department Stores", r"department stores?|百货商店|百货商场"),
        (5411, "Grocery Stores, Supermarkets", r"grocery stores?|supermarkets?|杂货店|超市"))
        if re.search(pattern, spec.get("question", ""), re.I)]


def dual(spec):
    q = spec.get("question", "")
    return (spec.get("sample_dataset") == "credit-card" and
            re.search(r"欺诈率|欺诈比例|欺诈占比|欺诈交易率|fraud rate", q, re.I)
            and re.search(r"卡别|卡种|卡片类型|卡类型|card.type", q, re.I)
            and not re.search(r"仅看已标注|只统计已标注|只看有标签|仅按|只要|仅返回", q))


def prompt(spec):
    text = (
        " 对比较问题先识别要比较的对象、维度、指标及口径。分组列全部输出，"
        "不要把未核实的简称直接作精确匹配，不确定映射就澄清，不能擅自放宽筛选。"
        "多维比较在 presentation 用 dimension 和 series 指定两个输出列名，"
        "measures 只列出用户关心的核心指标，样本量及辅助分母另列。"
        "用户明确列举分组值时在 presentation.expected 返回 {输出列名:[原文所列分组值]}，"
        "不要推测未给出的枚举。summary 只说明口径，不提前断言结论。")
    if spec.get("sample_dataset") == "credit-card":
        text += (" 商户字典 5411 对应 Grocery Stores, Supermarkets，5311 对应 Department Stores。"
                 "优先用 t.mcc 编码筛选，按 mcc_codes.description 输出完整名称，卡别指 cards.card_type。")
    if dual(spec):
        text += (
            " 同时返回两种分母。交易按 card_id 关联 cards.id，LEFT JOIN train_fraud_labels f ON f.transaction_id=t.id，"
            "不得过滤无标签行。若按商户与卡别比较，先输出商户类别、卡别。"
            "如需平均交易金额，使用所有交易 ROUND(AVG(t.amount),2) AS \"平均交易金额($)\"。"
            "设 F 为 SUM(CASE WHEN f.is_fraud THEN 1 ELSE 0 END)，L 为 COUNT(f.is_fraud)，N 为 COUNT(*)。"
            "输出 ROUND(100.0*F/NULLIF(L,0),4) AS \"欺诈率(%)\"、ROUND(100.0*F/NULLIF(N,0),4) AS \"全量占比(%)\"、"
            "N AS \"交易笔数\"、L AS \"已标注笔数\"、F AS \"欺诈笔数\"。展开表达式。"
            "主指标为已标注样本欺诈率，全量占比是已确认欺诈占全部交易的比例。"
            "presentation.measures 只列平均交易金额（若要求）和欺诈率，不列全量占比。")
    return text


def check_plan(tree, spec):
    from sqlglot import exp
    values = {v.name.lower() for v in tree.find_all(exp.Literal)}
    for code, label in categories(spec) if dual(spec) else ():
        if str(code) not in values and label.lower() not in values:
            raise Problem(f"请核实商户筛选，{label} 的 MCC 是 {code}，不要按简称精确匹配。")
    if dual(spec):
        required = {"欺诈率(%)", "全量占比(%)", "交易笔数", "已标注笔数", "欺诈笔数"}
        if required.difference(c.alias_or_name for c in tree.expressions):
            raise Problem("按约定列名返回两种分母的欺诈指标以及交易、标注、欺诈笔数。")
        joins = [j for j in tree.find_all(exp.Join) if j.this.name.lower() == "train_fraud_labels"]
        if not joins or any(j.side != "LEFT" for j in joins):
            raise Problem("请左连接标签表，保留未标注交易。")


def check_counts(data, spec):
    if not dual(spec):
        return
    names = [c["name"] for c in data["columns"]]
    for row in data["rows"]:
        total, known, fraud = (int(row[names.index(k)]) for k in ("交易笔数","已标注笔数","欺诈笔数"))
        if not 0 <= fraud <= known <= total:
            raise Problem("请核验欺诈笔数、标注笔数与总交易笔数的关系。")
        for key, base in (("欺诈率(%)",known), ("全量占比(%)",total)):
            value = row[names.index(key)]
            if ((not base and value is not None) or
                    (base and (value is None or abs(float(value)-100*fraud/base) > .00005001))):
                raise Problem(f"{key} 与分子分母不符，请保留四位小数，分母为零返回 NULL。")


def layout(data, spec, dims, numeric):
    """Resolve grouping keys and explicit filter values without querying additional rows."""
    from sqlglot import exp
    from .analysis import parse_query
    hint = data.get("presentation") or {}
    names = [c["name"] for c in data["columns"]]
    expected = {}
    def expect(i, value):
        expected.setdefault(i, set()).add(str(value).strip().casefold())

    for key in ("dimension","series"):
        name = hint.get(key)
        if name in names and names.index(name) not in dims:
            dims.append(names.index(name))
    for key, vals in hint.get("expected", {}).items():
        if key in names and names.index(key) in dims:
            for v in vals:
                if v.casefold() in spec.get("question", "").casefold():
                    expect(names.index(key), v)
    source = data.get("submitted_sql") or data.get("sql")
    if source:
        try:
            tree = parse_query(source,spec.get("source"))
        except Exception:
            tree = None
        if isinstance(tree, exp.Select) and len(tree.expressions)==len(names):
            group = tree.args.get("group")
            for i, item in enumerate(tree.expressions):
                field = item.this if isinstance(item, exp.Alias) else item
                if group and any((isinstance(g,exp.Literal) and not g.is_string and g.name==str(i+1))
                           or field==g or (isinstance(g,exp.Column) and g.name==names[i]) for g in group.expressions):
                    if i not in dims:
                        dims.append(i)
                if i not in dims or not isinstance(field, (exp.Column, exp.Extract, exp.Year, exp.Month)):
                    continue
                where = tree.args.get("where")
                if not where:
                    continue
                for cond in where.find_all(exp.In):
                    if (cond.this==field and not cond.find_ancestor(exp.Not, exp.Or)
                            and 1<len(cond.expressions)<=25 and all(isinstance(v,exp.Literal) for v in cond.expressions)):
                        for v in cond.expressions:
                            expect(i,v.name)
    if len(categories(spec)) == 2 and dual(spec):
        if len(dims)<2:
            return "缺少商户类别或卡别，无法完成交叉比较。"
        idx = next((i for i in dims if re.search("商户|商家|merchant|description|mcc",names[i],re.I)),dims[0])
        expected[idx] = {label.casefold() for _,label in categories(spec)}
        if not re.search(r"仅|只看|排除|不含|指定|Credit|Debit|预付|借记|贷记",spec.get("question", ""),re.I):
            other = next((i for i in dims if i!=idx and re.search("卡|card",names[i],re.I)),None)
            if other is not None:
                expected[other] = {"credit","debit","debit (prepaid)"}
    for i, values in expected.items():
        present = {str(r[i]).strip().casefold() for r in data["rows"]}
        missing = values - present
        if missing:
            return f"{names[i]}未返回 {', '.join(sorted(missing)[:5])[:180]}，请核对名称和筛选范围，缺失不等于零。"
    numeric[:] = [i for i in numeric if i not in dims]
    return None


def separate_breakdowns(data, spec, dims, numeric):
    """Recognize stacked, independently grouped distributions, not a two-way grid."""
    if len(dims) != 2 or not numeric or not data.get("rows"):
        return None
    from sqlglot import exp
    from .analysis import parse_query, fmt, number
    try:
        tree = parse_query(data.get("submitted_sql") or data["sql"], spec.get("source"))
    except Exception:
        return None
    if not isinstance(tree, exp.Union):
        return None
    # Only the two operands are result sets. WITH, ORDER and LIMIT belong to
    # the union and must not be interpreted as extra branches.
    arms, pending = [], [tree]
    while pending:
        branch = pending.pop()
        if isinstance(branch, exp.Union):
            pending.extend([branch.expression, branch.this])
        else:
            arms.append(branch)
    if not 2 <= len(arms) <= 32:
        return None
    labels, fields = [], set()
    for arm in arms:
        if not isinstance(arm, exp.Select) or len(arm.expressions) != len(data["columns"]):
            return None
        items = [col.unalias() for col in arm.expressions]
        tags = [i for i in dims if isinstance(items[i], exp.Literal) and items[i].is_string]
        if len(tags) != 1 or (labels and tag != tags[0]):
            return None
        tag = tags[0]
        key = next(i for i in dims if i != tag)
        group = arm.args.get("group")
        if not group or not isinstance(items[key], exp.Column) or len(group.expressions) != 1:
            return None
        g = group.expressions[0]
        if not (g == items[key] or isinstance(g, exp.Literal) and not g.is_string and g.name == str(key+1)
                or isinstance(g, exp.Column) and g.name == arm.expressions[key].alias_or_name):
            return None
        labels.append(items[tag].name)
        fields.add(items[key].name.casefold())
    # Identical fields can describe a real matrix, e.g. two years by city.
    if len(fields) != len(arms) or len(set(labels)) != len(arms):
        return None
    groups = {label: [] for label in labels}
    for row in data["rows"]:
        if row[tag] not in groups:
            return None
        groups[row[tag]].append(row)
    data["independent_groups"] = {"label":tag,"category":key,"measures":numeric}
    data.pop("chart_suggestion", None)
    data.pop("presentation", None)
    notes = ["各维度单独统计，不跨维度相加。未返回的类别不按零计算。"]
    facts = []
    for label, rows in groups.items():
        if not rows:
            notes.append(f"{label[:60]} 未返回数据。")
            continue
        if len({str(row[key]) for row in rows}) != len(rows):
            notes.append(f"{label[:60]} 类别重复，请核对分组粒度。")
            continue
        for i in numeric[:3]:
            values = [(row[key],number(row[i])) for row in rows]
            parts = [f"{str(k)[:50]} {fmt(v)}" for k,v in values[:5] if k is not None and v is not None]
            if parts and len(facts) < 8:
                suffix = "（仅列前 5 类）" if len(rows)>5 else ""
                facts.append(f"{label[:60]} · {data['columns'][i]['name']}{suffix}："+"，".join(parts)+"。")
    return facts, notes, []


def compare(data, dims, numeric):
    from .analysis import fmt, number
    from itertools import islice
    rows = data["rows"]
    names = [c["name"] for c in data["columns"]]
    hint = data.get("presentation") or {}
    a,b = dims
    if ("全量占比(%)" in names and re.search("商户|merchant",names[b],re.I)) or (
        "全量占比(%)" not in names and (names[b]==hint.get("dimension") or names[a]==hint.get("series") or (not hint.get("dimension") and a>b))):
        a,b = b,a
    cells = {(str(r[a]),str(r[b])): r for r in rows}
    if len(cells)!=len(rows) or any(r[a] is None or r[b] is None for r in rows):
        return [], ["组合键为空或重复，无法逐组比较，请核对统计粒度。"], []
    groups = list(dict.fromkeys(k[0] for k in cells))
    series = list(dict.fromkeys(k[1] for k in cells))
    missing = len(groups)*len(series)-len(cells)
    notes, facts, signals = [], [], []
    if missing:
        gaps = islice((f"{x[:36]} / {y[:36]}" for x,y in product(groups,series) if (x,y) not in cells),3)
        notes.append(f"有 {missing} 个组合未返回，例如 {'、'.join(gaps)}。缺失不按零处理，仅比较完整分组。")
    primary = [i for i in numeric if names[i] in hint.get("measures",[])]
    if {"全量占比(%)","欺诈率(%)","已标注笔数","交易笔数","欺诈笔数"} <= set(names):
        primary = [i for i in numeric if re.search("平均|avg|均额|欺诈率",names[i],re.I)]
        notes.append("欺诈率按已标注交易计算。全量占比为已确认欺诈笔数除以全部交易笔数，未标注交易状态未知。")
        if all(number(r[names.index(key)]) is not None for r in rows for key in ("交易笔数","已标注笔数")):
            known = sum(int(r[names.index("已标注笔数")]) for r in rows)
            total = sum(int(r[names.index("交易笔数")]) for r in rows)
            if total:
                notes.append(f"所列分组共 {total:,} 笔，标签覆盖 {known/total:.2%}，不能把已标注样本的欺诈率直接外推到全部交易。")
    metrics = (primary or numeric)[:4]
    if max(len(groups),len(series))>40:
        return [], notes+["分组过多，请缩小比较范围后查看分组图。"], []
    if not metrics:
        return [], notes+["结果缺少可比较的数值指标。"], []
    data["matrix"] = {"dimensions":[a,b],"metrics":metrics}
    for i in metrics:
        label = names[i]
        pct = bool(re.search("[%％]|_pct$",label,re.I))
        def display(n):
            if pct:
                return (fmt(n) if 0<abs(n)<.0001 else f"{n:.4f}".rstrip("0").rstrip("."))+"%"
            return "$"+f"{n:,.2f}" if "$" in label else fmt(n)
        def gap(n):
            return display(n).rstrip("%")+" 个百分点" if pct else display(n)
        vals = {k:number(r[i]) for k,r in cells.items()}
        if None in vals.values():
            notes.append(f"{label} 存在空值或精度不足，跳过受影响的比较。")
        parts = []
        complete = [x for x in groups if all(vals.get((x,y)) is not None for y in series)]
        def spread(x):
            values = [vals[x,y] for y in series]
            return max(values)-min(values)
        # Prioritize the largest observable differences, regardless of SQL order.
        ranked = sorted(complete,key=spread,reverse=True)
        if 2 <= len(groups) <= 5 and len(series) in (3,4) and len(complete)==len(groups):
            orders = {tuple(sorted(series,key=lambda y:-vals[x,y])) for x in groups}
            if len(orders)==1 and all(len({vals[x,y] for y in series})==len(series) for x in groups):
                parts.append(f"各{names[a]}的{names[b]}排序一致，"+" > ".join(y[:40] for y in next(iter(orders))))
        for x in ranked[:4]:
            if len(series)<2:
                break
            ordered = sorted(series,key=lambda y:-vals[x,y])
            hi,lo = vals[x,ordered[0]],vals[x,ordered[-1]]
            if hi==lo:
                parts.append(f"{x[:60]} 各组相同，均为 {display(hi)}")
                continue
            def labels(v):
                return "、".join([y[:45] for y in ordered if vals[x,y]==v][:3])
            if parts and "排序一致" in parts[0]:
                parts.append(f"{x[:60]} 首尾相差 {gap(hi-lo)}")
            else:
                parts.append(f"{x[:60]} 中 {labels(hi)} 最高（{display(hi)}），{labels(lo)} 最低（{display(lo)}），相差 {gap(hi-lo)}")
        if len(groups)==2:
            x,z = groups
            diffs = [(y,vals[x,y]-vals[z,y]) for y in series
                     if vals.get((x,y)) is not None and vals.get((z,y)) is not None]
            if diffs:
                parts.append(f"{x[:60]} 相比 {z[:60]}，"+"，".join(
                    f"{y[:36]} "+("持平" if v==0 else ("高 " if v>0 else "低 ")+gap(abs(v))) for y,v in diffs[:4]))
        if parts:
            facts.append(label+"，"+"；".join(parts)+"。")
            valid = [v for v in vals.values() if v is not None]
            signals.append(dict(kind="percentage" if pct else "measure",min=min(valid),max=max(valid),
                                gap=round(max(valid)-min(valid),8)))
    if not facts:
        notes.append("没有完整可比的组合，不能推断组间差异。")
    if len(groups)>4 or len(series)>4:
        notes.append("仅摘要部分分组，全部返回值见表格。")
    return facts, notes, signals
