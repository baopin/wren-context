"""Pre-execution checks and evidence for the isolated first-value cohort."""
import json
import re
from pathlib import Path

from . import exploration
from .storage import Problem


def catalog(spec):
    return exploration.snapshot(spec["root"],spec.get("connection_revision"),spec["release_id"])


def metadata(spec):
    # Real-source pilots send only authorized schema, never DDL, examples or physical connection properties.
    models=catalog(spec)[1]
    fields={m["name"]:set(m["fields"]) for m in models.values()}
    return json.dumps([dict(name=m["name"],columns=[(c["name"],c["type"]) for c in m.get("columns",[])
                         if c["name"] in fields[m["name"]]]) for m in catalog(spec)[0]["models"]
                         if m["name"] in fields],ensure_ascii=False)


def ambiguity(spec):
    """Only resolve a choice explicitly; never pick the first value by sort order."""
    q=spec["question"]
    if (re.search(r"(平均|综合|总体|合并)[\w]{0,8}(?<!频)(?<!效)(?<!汇)(?<!利)(率|占比|比例)|average .{0,16}rate",q,re.I)
            and not re.search(r"等权|加权|分子.*之和|分母.*之和|合并分母|两种口径|unweighted|weighted",q,re.I)):
        return ("各组样本量可能不同。要合并分母，还是各组等权？",
                [{"label":"合并分母","description":"分子之和除以分母之和。"},
                 {"label":"各组等权","description":"只对分母为正的分组比例求均值。"},
                 {"label":"两种口径","description":"并列展示合并比例和等权平均。"}])
    # A generic follow-up or a skipped clarification doesn't identify a field.
    candidates={}
    for model in catalog(spec)[1].values():
        for field in model["metrics"]:
            key=field["label"]
            candidates.setdefault(key,[]).append(model["name"]+"."+field["name"])
    for name,refs in candidates.items():
        if len(refs)>1 and name in spec["question"] and not any(x in spec["question"] for x in refs):
            return (f"“{name}”有多个来源。请选择一个字段；未确认时仅可查看定义，不能合并比较。",
                    [{"label":x,"description":"仅按该模型的单表记录统计。"} for x in refs[:5]])


def rules(root,table,metric):
    """Recognize a narrow SQL pattern from published rules. Never execute free-form text."""
    folder=Path(root)/"knowledge"/"rules"
    found=set()
    for f in folder.glob("*.md"):
        if f.is_symlink():
            continue
        text=f.read_text(encoding="utf8")
        pattern=r"\bCASE\s+WHEN\s+(\w+)\s*(?:<>|!=)\s*'([\w .()-]{1,60})'\s+THEN\s+(\w+)\s+END\b"
        for key,value,target in re.findall(pattern,text,flags=re.I):
            if target.lower()==metric.lower() and re.search(r"\b"+re.escape(table)+r"\."+re.escape(key)+r"\b",text,re.I):
                found.add((key,value))
    if len(found)>1:
        raise Problem("已发布规则对同一指标存在不同排除条件，请先确认定义。")
    return next(iter(found),None)


def guard_sql(spec,sql):
    from .analysis import parse_query,check_grain
    from sqlglot import exp
    tree=parse_query(sql,spec["source"])
    manifest,models,_=catalog(spec)
    if tree.find(exp.Join):
        check_grain(tree,manifest.get("relationships",[]))
        edges=set()
        for left,model in models.items():
            for right,x,y in model.get("parents",[]):
                pair=((left.lower(),x.lower()),(right.lower(),y.lower()))
                edges.update((pair,pair[::-1]))
        for node in tree.find_all(exp.Select):
            tables={t.alias_or_name.lower():t.name.lower() for t in node.find_all(exp.Table) if t.find_ancestor(exp.Select) is node}
            for join in node.args.get("joins",[]):
                cond=join.args.get("on")
                if isinstance(cond,exp.EQ) and all(isinstance(c,exp.Column) for c in (cond.left,cond.right)):
                    cols=(cond.left,cond.right)
                    pair=tuple((tables.get(c.table.lower()),c.name.lower()) for c in cols)
                    if pair in edges and join.this.alias_or_name.lower() in {c.table.lower() for c in cols}:
                        continue
                visible_keys = { (m["name"].lower(), f.lower()): m["name"]+"."+f
                                 for m in models.values() for f in m["fields"] }
                requested = [visible_keys.get((tables.get(c.table.lower()), c.name.lower()))
                             for c in cond.find_all(exp.Column)] if cond else []
                keys = "、".join(dict.fromkeys(k for k in requested if k)) or "两表的关联字段"
                raise Problem(f"未确认关联键或基数（{keys}）。请先按单表统计，或到建模确认两端关联字段与方向。",409,"missing_relation")
    if not spec.get("sample_dataset"):
        hidden={c["name"].lower() for m in manifest["models"] for c in m.get("columns",[]) if not exploration.visible(c)}
        if any(c.name.lower() in hidden for c in tree.find_all(exp.Column)) or any(not isinstance(s.parent,exp.Count) for s in tree.find_all(exp.Star)):
            raise Problem("只能选择明确授权的分析字段。")
    tables=list(tree.find_all(exp.Table))
    if len(tables)!=1 or not isinstance(tree,exp.Select):
        return sql,None
    table=tables[0]
    for measure in tree.find_all(exp.Avg,exp.Sum):
        inner=measure.this
        for col in inner.find_all(exp.Column):
            rule=rules(spec["root"],table.name,col.name)
            if not rule:
                continue
            key,value=rule
            model=models.get(table.name,{})
            if key not in model.get("fields",[]) or tree.args.get("where") or len(list(tree.find_all(exp.Select)))!=1:
                raise Problem("需按已发布规则保留原始分组。请使用单表条件聚合，勿在 WHERE 排除分组。")
            cond=exp.NEQ(this=exp.column(key,table=col.table or None,quoted=True),expression=exp.Literal.string(value))
            qualified=exp.Case().when(cond,col.copy())
            if not isinstance(inner,(exp.Column,exp.Case)) or (isinstance(inner,exp.Case) and
                    inner.sql(normalize=True,identify=True)!=qualified.sql(normalize=True,identify=True)):
                raise Problem("指标定义与项目规则冲突，请核对已发布条件聚合。")
            if sum(1 for a in tree.find_all(exp.Avg,exp.Sum) if any(c.name==col.name for c in a.find_all(exp.Column)))!=1:
                raise Problem("请先单独核查该指标的排除口径。")
            measure.set("this",qualified)
            # The proposed COUNT(metric) can be labelled "valid" even though
            # it still includes excluded records. Use just one canonical pair.
            keep=[]
            for expr in tree.expressions:
                count=expr.unalias()
                if isinstance(count,exp.Count) and any(
                    c.name.lower()==col.name.lower() for c in count.find_all(exp.Column)
                ):
                    if isinstance(count.this,exp.Distinct):
                        raise Problem("请分开核对去重计数与有效样本数。")
                    continue
                if expr.alias in {"原始非空数","有效样本数"}:
                    raise Problem("计数名称与已发布规则冲突，请核对样本范围。")
                keep.append(expr)
            if len(keep)!=len(tree.expressions):
                for clause in ("order","group"):
                    node=tree.args.get(clause)
                    if node and any(isinstance(e.unnest(),exp.Literal) or
                            isinstance(e,exp.Ordered) and isinstance(e.this,exp.Literal)
                            for e in node.expressions):
                        raise Problem("请用字段名明确分组和排序。")
                tree.set("expressions",keep)
            for expr,name in [(col,"原始非空数"),(qualified,"有效样本数")]:
                tree.append("expressions",exp.alias_(exp.Count(this=expr.copy()),name,quoted=True))
            from wren.mdl.cte_rewriter import get_sqlglot_dialect
            from wren.model.data_source import DataSource
            from .sources import dialect
            return tree.sql(dialect=get_sqlglot_dialect(DataSource(dialect(spec["source"])))),f"已按项目规则计算 {col.name}，仅纳入 {key} 不为空且不等于 {value} 的记录。保留原始分组，分母为零时不可计算。"
    # Supply evidence for simple grouped averages, even if the model forgot it.
    # Leave windows, DISTINCT, filters and calculated measures alone.
    means = list(tree.find_all(exp.Avg))
    if (tree.args.get("group") and len(means)==1 and isinstance(means[0].this,exp.Column)
            and not tree.args.get("distinct") and len(list(tree.find_all(exp.Select)))==1
            and not tree.find(exp.Window,exp.Filter)):
        column = means[0].this
        counts = [e.unalias().this for e in tree.expressions if isinstance(e.unalias(),exp.Count)]
        labels = set(tree.named_selects)
        for expr,label in [(exp.Star(),"记录数"),(column,"有效样本数")]:
            if any(x==expr for x in counts):
                continue
            if label in labels:
                label = "核对" + label
            tree.append("expressions",exp.alias_(exp.Count(this=expr.copy()),label,quoted=True))
        from wren.mdl.cte_rewriter import get_sqlglot_dialect
        from wren.model.data_source import DataSource
        from .sources import dialect
        return tree.sql(dialect=get_sqlglot_dialect(DataSource(dialect(spec["source"])))),None
    return sql,None


def limit_scope(data, source):
    """Record SQL pagination separately from rows cut by the driver."""
    from .analysis import parse_query
    if data.get("truncated"):
        data["incomplete"]=True
        for k in ("presentation","matrix","chart_suggestion"):
            data.pop(k,None)
        data["analysis"]={"facts":[],"notes":["返回行数已截断，不能作全量比较或完整导出。"],
                          "direction":"请收窄筛选或先按目标范围汇总。","method":"local"}
        data.pop("answer",None)
        data.pop("followups",None)
        return
    sql=data.get("submitted_sql") or data.get("sql")
    if not sql:
        return
    try:
        tree=parse_query(sql,source)
        limited=any(node.args.get("limit") is not None or node.args.get("offset") is not None
                    for node in tree.walk())
    except Exception:
        limited=True
    if limited:
        data["limited_scope"]=True
        a=data.setdefault("analysis",dict(facts=[],notes=[],method="local"))
        a["notes"].insert(0,"仅比较本次返回的记录，查询范围有限，不能推断全局排名或全量占比。")
        a["facts"]=[s if "返回结果中" in s else "在返回范围内，"+s for s in a["facts"]]
        a.setdefault("direction","请对完整范围重新聚合后核实。")


def qualify(data):
    rows=data.get("rows",[])
    if not rows or not data.get("analysis"):
        return
    a=data["analysis"]
    notes=a["notes"]
    names=[c["name"] for c in data["columns"]]
    if names[-2:]==["原始非空数","有效样本数"]:
        for r in rows[:30]:
            if r[-2] and not r[-1]:
                notes.append(f"{r[0]} 原始非空 {r[-2]} 条，参与 0 条，全部被规则排除，不能排名。")
        if any(not r[-1] for r in rows):
            a["facts"]=[]
            a["direction"]="先核对适用规则与各组有效样本，再决定是否比较。"
    if any(re.search("年月|月份|month",x,re.I) for x in names):
        notes.append("未核实同步截止日与期间完整性。末月仅展示观测值，请用完整周期分析核对变化。")
        a["facts"]=[]
        a["direction"]="确认同步截止日，核对缺月及可比期间。"
    for i,name in enumerate(names):
        if re.search("记录数|样本数|笔数|_count|^count$",name,re.I) and any(isinstance(r[i],(int,float)) and r[i]<5 for r in rows):
            notes.append("部分组样本不足 5 条，仅描述当前观察，不能推断长期表现。")
            if not any("全部被规则排除" in msg or "完整性" in msg for msg in notes):
                a["direction"]="先扩大样本或核查采集范围，再决定是否跟进。"
            # Do not promote a tiny group to a leader/laggard in the narrative.
            a["facts"]=[s for s in a["facts"] if not re.search("最高|最低|排名|首位|末位|优于|领先",s)]
        if re.search("城市|地区|地域|city|region",name,re.I) and any(str(r[i]).upper() in {"ONLINE","WEB","线上","网络"} for r in rows):
            notes.append("地域字段混有渠道值，已保留原始分组。请先区分线上渠道与实体地域，暂停地域排名。")
            data["incomplete"]=True
            a["facts"]=[]
            a["direction"]="确认分类映射后重新比较。"
    if any(re.search("平均|均值|avg",name,re.I) and len(rows)>1 and len({str(r[i]) for r in rows})==1 for i,name in enumerate(names)):
        notes.append("返回精度下均值没有差异。核查原始样本或改用其他指标。")
        if not data.get("incomplete") and not any("全部被规则排除" in msg for msg in notes):
            a["direction"]="当前均值无法区分这些组，请先核查有效样本，或改用其他指标。"
        data["followups"]=["按相同分组核对有效样本数、缺失值和原始取值范围。"]
    if any(re.search("记录数|样本数|笔数",x) for x in names):
        a["facts"]=[x for x in a["facts"] if not re.search("样本数|记录数",x) or not any("不足" in n for n in notes)]
        notes[:]=[x for x in notes if "两项指标的组间差异方向相反" not in x]
    a["notes"]=list(dict.fromkeys(notes))

def scoped_next(spec, data):
    """Only reuse identifiers from the authorized schema, never previous rows or literals."""
    from .analysis import parse_query
    from sqlglot import exp
    if not data.get("analysis") or not data.get("rows") or data.get("review_required"):
        return
    restricted = not spec.get("sample_dataset")
    if restricted:
        # Context-dependent suggestions can't be resolved when history is withheld.
        data["followups"] = []
    tree = parse_query(data["sql"], spec["source"])
    tables = list(tree.find_all(exp.Table))
    if len(tables)!=1 or len(list(tree.find_all(exp.Select)))!=1:
        return
    model = next((m for m in catalog(spec)[1].values() if m["name"].lower()==tables[0].name.lower()), None)
    if not model:
        return
    name = model["name"]
    safe = {s.lower():s for s in model["fields"] if re.fullmatch(r"\w+",s)}
    if not re.fullmatch(r"\w+",name):
        return
    sums = list(tree.find_all(exp.Sum))
    if len(sums)==1 and isinstance(sums[0].this,exp.Column) and not tree.find(exp.Join):
        metric=safe.get(sums[0].this.name.lower())
        if metric:
            data["analysis"]["notes"].append(f"汇总粒度为 {name} 单表记录，每条记录的 {metric} 只累计一次。")
    if not restricted or data.get("incomplete") or any(tree.args.get(k) for k in ("where","having","qualify","joins")):
        return
    group = tree.args.get("group")
    if not group or not all(isinstance(c,exp.Column) and c.name.lower() in safe for c in group.expressions):
        return
    keys = "、".join(safe[c.name.lower()] for c in group.expressions)
    averages = list(tree.find_all(exp.Avg))
    if not keys or len(averages)!=1 or not isinstance(averages[0].this,exp.Column):
        return
    metric=safe.get(averages[0].this.name.lower())
    if metric and not rules(spec["root"],name,metric):
        data["followups"] = [f"在 {name} 全表按 {keys} 分组，列出各组 {metric} 的最小值、均值、最大值及非空样本数，不排除极端值。"]
