"""Read-only discovery from the active, published semantic model. No database I/O."""
from functools import lru_cache
import json
import logging
import re
from pathlib import Path

from .storage import Problem

# Business vocabulary translates field names, never selects questions by source or dataset ID.
LABELS = dict(amount="金额", price="价格", sales="销售记录", revenue="收入", salary="薪资",
              shipping_costs="运费", credit_score="信用分数", credit_limit="信用额度",
              score_overall="总体评分", review_score="评价分数", stock_levels="库存量",
              revenue_generated="收入", order_quantities="订购量", payment_value="支付金额",
              order_status="订单状态", customer_state="客户所在地", card_type="卡别",
              card_brand="卡品牌", shipping_carriers="承运商", transportation_modes="运输方式",
              product_type="商品类型", gender="性别", user_gender="用户性别", city="城市",
              region="地区", department="部门", channel="渠道", status="状态",
              severity="严重级别", event_type="事件类型", traveller_type="旅客类型",
              orders="订单", customers="客户", transactions="交易", products="商品",
              employees="员工", reviews="评价", payments="支付", cards="卡片",
              users="用户", hotels="酒店", shipping="运输", salaries="薪资记录",
              hire_date="入职日期", order_purchase_timestamp="下单时间", review_date="评价日期",
              date="日期", created_at="创建时间",merchant_city="商户城市",merchant_state="商户所在州",
              payment_type="支付方式", payment_installments="分期次数", order_payments="订单支付",
              inspection_results="检验结果",product_category_name="商品类别",freight_value="运费",
              dept_emp="任职记录",dept_manager="部门管理记录",dept_name="部门名称",departments="部门",
              titles="职位记录",title="职位",from_date="开始日期",to_date="结束日期",
              mcc_codes="商户类别",train_fraud_labels="欺诈标签",is_fraud="是否欺诈",
              order_items="订单明细",order_reviews="订单评价", geolocation="地理位置",
              geolocation_city="城市",geolocation_state="州",latency_ms="延迟（毫秒）",
              product_weight_g="商品重量（克）",lead_time="交付周期",number_of_products_sold="销量",
              score_cleanliness="清洁评分",score_comfort="舒适度评分",country="国家",age_group="年龄段",
              birth_date="出生日期",current_age="年龄",retirement_age="退休年龄",
              total_debt="负债总额",yearly_income="年收入",product_photos_qty="商品图片数",
              order_delivered_customer_date="送达时间",shipping_limit_date="发货截止日期",
              order_approved_at="订单确认时间",order_delivered_carrier_date="交承运商时间",
              order_estimated_delivery_date="预计送达日期",use_chip="交易方式",errors="错误类型",
              customer_city="客户城市")
PRIVATE = re.compile(r"password|secret|token|邮箱|email|phone|mobile|address|身份证|电话|密码|密钥|地址|姓名|card_number|cvv|ssn|(?:^|_)(?:first|last|full|user|real)_?name$|ip_address",re.I)
VALUE = re.compile("amount|value|revenue|sales|cost|duration|latency|price|quantity|delay|score|salary|income|volume|stock|weight|profit|balance|time_ms|distance|金额|销售|薪资|工资|成本|时长|价格|评分|数量|交易额|库存|延迟",re.I)
KEY = re.compile(r"(?:^|_)(id|no|numid|uuid|guid|key|sku|code|zip|mcc|year|month|lat|lon|lng|latitude|longitude|pin|hash|seq|sequential|serial|index|rank|ordinal|sequence|rownum)(?:_|$)|(?:Id|ID)$|编号|编码|邮编|序号|工号|经度|纬度|年份|证件|日期")
NUM = re.compile("tinyint|smallint|mediumint|bigint|integer|int|uint|double|float|real|numeric|decimal|number",re.I)
TIME = re.compile("timestamp|datetime|date",re.I)
TEXT = re.compile("char|varchar|nvarchar|string|bool|text|enum|bpchar",re.I)
CATEGORY = re.compile("type|category|brand|region|city|country|state|status|level|channel|mode|gender|department|class|severity|类别|类型|等级|地区|渠道|部门|状态",re.I)


def title(field):
    props = field.get("properties") or {}
    raw = field["name"]
    display = props.get("displayName") or field.get("displayName") or props.get("description")
    if isinstance(display,str) and re.fullmatch(r"[\w\u4e00-\u9fff ()（）·-]{1,24}",display.strip()) and display.casefold() != raw.replace("_"," ").casefold():
        return display.strip()
    return LABELS.get(raw.lower(),raw)


def visible(field):
    name = field.get("name","")
    return (bool(re.fullmatch(r"[\w\u4e00-\u9fff -]{1,120}", name)) and not field.get("isHidden")
            and not field.get("relationship") and not PRIVATE.search(name))


def classify(model):
    info = dict(name=model["name"],label=title(model),metrics=[],dims=[],times=[],fields=[],links=[])
    for col in model.get("columns",[]):
        if not visible(col):
            continue
        name = col["name"]
        kind = str(col.get("type",""))
        info["fields"].append(name)
        normal = re.sub(r"([a-z])([A-Z])",r"\1_\2",name).lower()
        if name==model.get("primaryKey") or (not TIME.match(kind) and (KEY.search(normal) or normal.endswith(("_number","_nbr")))):
            continue
        if TIME.match(kind):
            role = "times"
        elif NUM.match(kind) and not re.search("_base$|_baseline$|flag|^is_|比率|_rate$|_pct$|^has_|^is[A-Z]|标志", name):
            role = "metrics"
        elif TEXT.match(kind) and not re.search(r"comment|description|text|content|message|_date$|expires|备注|详情|内容|描述",name,re.I):
            role = "dims"
        else:
            continue
        info[role].append(dict(name=name,label=title(col)))
    info["dims"].sort(key=lambda f:not CATEGORY.search(f["name"]))
    info["metrics"].sort(key=lambda f:(not VALUE.search(f["name"]),f["name"].lower() not in LABELS))
    info["times"].sort(key=lambda f:bool(re.search("birth|birthday|expires|to_date|出生|失效",f["name"],re.I)))
    return info


def schema(manifest):
    models = {m["name"]:classify(m) for m in manifest.get("models",[]) if visible(m)}
    edges = []
    for rel in manifest.get("relationships",[]):
        pair = rel.get("models",[])
        if len(pair)!=2 or pair[0]==pair[1] or not all(x in models for x in pair):
            continue
        # Only an explicit equality with visible endpoints is eligible.
        match = re.fullmatch(r'\s*"?(\w+)"?\."?(\w+)"?\s*=\s*"?(\w+)"?\."?(\w+)"?\s*',rel.get("condition") or "")
        if not match:
            continue
        a,x,b,y = match.groups()
        if {a,b}!=set(pair) or x not in models[a]["fields"] or y not in models[b]["fields"]:
            continue
        for table,key in ((a,x),(b,y)):
            for role in ("metrics","dims"):
                models[table][role] = [c for c in models[table][role] if c["name"]!=key]
        edge = f"{a}.{x} = {b}.{y}"
        edges.append(edge)
        for name in pair:
            models[name]["links"].append(edge)
        join = rel.get("joinType")
        if join in ("MANY_TO_ONE","ONE_TO_MANY","ONE_TO_ONE"):
            left,right = pair[::-1] if join=="ONE_TO_MANY" else pair
            keys={a:x,b:y}
            models[left].setdefault("parents",[]).append((right,keys[left],keys[right]))
    return models,edges


@lru_cache(maxsize=8)
def snapshot(root, revision, release):
    manifest=json.loads((Path(root)/"target/mdl.json").read_text())
    return (manifest,*schema(manifest))


def drafts(m, models):
    """Each draft has an executable logical SQL witness, not a prediction about data values."""
    name,label=m["name"],m["label"]
    base=f' FROM "{name}"'
    def offer(kind,text,why,select,fields,tail="",priority=5,other=None):
        return dict(kind=kind,question=text,why=why,model=name,fields=fields,related=other,
                    sql="SELECT "+select+base+tail,priority=priority)
    for dim in m["dims"][:3]:
        col=dim["name"]
        tail=f' GROUP BY "{col}" ORDER BY COUNT(*) DESC LIMIT 10'
        for metric in m["metrics"][:2]:
            value=metric["name"]
            yield offer("对比",f'按{dim["label"]}看，{label}的平均{metric["label"]}有何差异？列出记录数最多的 10 组及各组记录数。',
                        f'对照样本量，判断哪些{dim["label"]}的{metric["label"]}值得进一步分析。',
                        f'"{col}", AVG("{value}"), COUNT(*)',[col,value],tail,1)
        yield offer("分布",f'{label}按{dim["label"]}分组，记录数最多的 10 组是哪些？',
                    "先看数据集中在哪些类别，再决定从哪一组深入。",f'"{col}", COUNT(*)',[col],tail,3)
    for other,key,fk in m.get("parents",[])[:4]:
        parent=models[other]
        if not parent["dims"]:
            continue
        dim=parent["dims"][0]
        col=dim["name"]
        tail=(f' LEFT JOIN "{other}" ON "{name}"."{key}" = "{other}"."{fk}"'
              f' GROUP BY "{other}"."{col}" ORDER BY COUNT(*) DESC LIMIT 10')
        metric=m["metrics"][:1]
        extra=f'及平均{metric[0]["label"]}' if metric else ""
        yield offer("关联",f'按{parent["label"]}的{dim["label"]}分组，{label}的记录数{extra}是多少？按记录数取前 10 组。',
                    "利用已发布关系比较不同群体，保留未匹配记录。",
                    f'"{other}"."{col}", COUNT(*)'+(f', AVG("{name}"."{metric[0]["name"]}")' if metric else ""),
                    [key,other+"."+fk,other+"."+col]+[v["name"] for v in metric],tail,2,other)
    for t in m["times"][:2]:
        col=t["name"]
        yield offer("概览",f'{label}的{t["label"]}从哪一天到哪一天？有多少条记录缺少时间？',
                    "确认实际覆盖期，避免使用没有数据的日期窗口。",
                    f'MIN("{col}"), MAX("{col}"), COUNT(*)-COUNT("{col}")',[col],"",2)
        if re.search("birth|birthday|expires|to_date|出生|失效",t["name"],re.I):
            continue
        metric = m["metrics"][:1]
        text = f'平均{metric[0]["label"]}和记录数' if metric else "记录数"
        select = f', AVG("{metric[0]["name"]}")' if metric else ""
        priority=3 if re.search("limit|estimated|deadline|计划|预计",col,re.I) else 1
        yield offer("趋势",f'{label}按{t["label"]}逐月统计，{text}如何变化？取最后 12 个有数据的月份，保留年份。',
                    "观察月度波动，留意首尾月份可能不完整。",
                    f'EXTRACT(YEAR FROM "{col}"), EXTRACT(MONTH FROM "{col}"), COUNT(*)'+select,[col]+[v["name"] for v in metric],
                    f' WHERE "{col}" IS NOT NULL GROUP BY 1,2 ORDER BY 1 DESC,2 DESC LIMIT 12',priority)
    if m["metrics"] and m["dims"]:
        v,dim=m["metrics"][0],m["dims"][0]
        value,col=v["name"],dim["name"]
        yield offer("待检查",f'{label}中，哪些{dim["label"]}的{v["label"]}波动范围最大？列出最大值与最小值之差、有效记录数，取前 10 组。',
                    "优先核查波动大的组。极差受样本量和极端值影响，不能直接判为异常。",
                    f'"{col}", MAX("{value}")-MIN("{value}"), COUNT("{value}")',[col,value],
                    f' WHERE "{value}" IS NOT NULL GROUP BY "{col}" ORDER BY 2 DESC LIMIT 10',2)
    for v in m["metrics"][:3]:
        col=v["name"]
        yield offer("概览",f'{label}的{v["label"]}最低、平均和最高分别是多少？',
                    "看清数值范围，判断均值是否值得进一步拆解。",
                    f'MIN("{col}"), AVG("{col}"), MAX("{col}")',[col],"",3)
    eligible=m["metrics"]+m["dims"]+m["times"]
    if eligible:
        field=eligible[0]
        col=field["name"]
        yield offer("质量",f'{label}中有多少条记录缺少{field["label"]}？占全部记录的百分比是多少？',
                    "检查缺失是否会影响后续统计，空表不计算比例。",
                    f'COUNT(*)-COUNT("{col}"),100.0*(COUNT(*)-COUNT("{col}"))/NULLIF(COUNT(*),0)',[col],"",4)
    elif m["fields"]:
        yield offer("概览",f'{label}共有多少条记录？',"当前可用字段有限，先确认数据规模。","COUNT(*)",[])


def build(manifest, models, edges, source, topic):
    from .runtime import check_sql
    from .analysis import parse_query
    from sqlglot import exp
    from wren.mdl.cte_rewriter import get_sqlglot_dialect
    from wren.model.data_source import DataSource
    from .sources import dialect
    if topic and topic not in models:
        raise Problem("该主题不可用，请刷新数据概览。",409)
    ranked=sorted(models.values(),key=lambda m:(
        -int(bool(m["metrics"] and m["dims"])), -int(any(VALUE.search(v["name"]) for v in m["metrics"])),
        -int(bool(m["times"] and m["dims"])), -len(m["links"]),m["name"]))
    chosen=[models[topic]] if topic else ranked[:12]
    cards=[]
    engine=get_sqlglot_dialect(DataSource(dialect(source)))
    for model in chosen:
        seen=set()
        for item in drafts(model,models):
            key=item["kind"] if not topic else item["question"]
            if key in seen:
                continue
            try:
                stmt=parse_query(item.pop("sql"),"duckdb")
                if not isinstance(stmt,exp.Select):
                    continue
                aliases={t.name for t in stmt.find_all(exp.Table)}
                if not all(c.name in models[c.table or model["name"]]["fields"] for c in stmt.find_all(exp.Column)):
                    continue
                if aliases!={model["name"]}|({item["related"]} if item["related"] else set()):
                    continue
                check_sql(stmt.sql(dialect=engine),source,manifest)
            except Exception as exc:
                logging.getLogger(__name__).debug("explore plan unavailable: %s",type(exc).__name__)
                continue
            seen.add(key)
            cards.append(item)
    cards.sort(key=lambda c:(c["priority"], c["kind"]=="趋势" and not any(
        re.search("order_purchase|hire_date|review_date|created|event|transaction|下单|入职",f,re.I) for f in c["fields"])))
    # Interleave distinct intents before showing another similar question.
    ordered=[]
    while cards:
        selected=set()
        for c in cards[:]:
            if c["kind"] not in selected:
                selected.add(c["kind"])
                ordered.append(c)
                cards.remove(c)
    def compact(m):
        return {k:m[k] for k in ("name","label","dims","metrics","times","links")}
    return dict(count=len(models),metrics=sum(len(m["metrics"]) for m in ranked),
                dims=sum(len(m["dims"]) for m in ranked),links=len(edges),
                topics=[dict(name=m["name"],label=m["label"]) for m in ranked],
                detail=[compact(m) for m in chosen[:5]],questions=ordered)


@lru_cache(maxsize=64)
def explore(root,revision,release,source,topic=""):
    return build(*snapshot(root,revision,release),source,topic)


def next_steps(spec, data):
    """Use local result shape and observed gaps. Never place row values in the next prompt."""
    if data.get("review_required") or "rows" not in data or not spec.get("root"):
        return
    if data.get("incomplete") or not data["rows"]:
        data["followups"]=["请检查上一条 SQL 的筛选条件和关联方式，逐步统计各条件下的记录数，定位哪一步没有匹配记录。"]
        return
    if data.get("truncated"):
        data["followups"]=["在原筛选范围内先统计总记录数，核对当前结果覆盖了多少记录。"]
        return
    from sqlglot import exp
    from .analysis import parse_query
    try:
        tree=parse_query(data.get("submitted_sql") or data["sql"],spec["source"])
        models=snapshot(spec["root"],spec.get("connection_revision"),spec["release_id"])[1]
    except (KeyError,ValueError,OSError,Problem):
        return
    refs=[t.name for t in tree.find_all(exp.Table) if t.name in models]
    if not refs:
        return
    used={c.name for c in tree.find_all(exp.Column)}
    steps=[]
    rows=data["rows"]
    if len(rows)==1 and any(v is None for v in rows[0]):
        steps.append("沿用上次条件，分别统计总记录数和指标非空记录数，检查是否有有效样本。")
    elif any(v is None for row in rows for v in row):
        steps.append("上次有空值。保持原分组，逐组列出总记录数、原始指标非空数和按原业务规则实际参与计算的记录数，区分数据缺失和口径排除。")
    matrix=data.get("matrix")
    if len(rows)>1 and not steps and tree.find(exp.Extract) and tree.args.get("group"):
        steps.append("沿用上次的月度口径，哪些相邻自然月的记录数变化最大？列出增减量，跳过缺月和不完整月份。")
    if matrix and len(rows)>1:
        a,b=matrix["dimensions"]
        if len({r[a] for r in rows})*len({r[b] for r in rows})>len(rows):
            steps.append("沿用刚才的两项分组，哪些组合没有匹配记录？区分无记录与指标为零。")
        else:
            steps.append("沿用刚才的指标和分组，哪一组内最高值与最低值相差最大？同时列出各组样本量。")
    elif len(rows)>1 and data.get("analysis",{}).get("facts") and tree.args.get("group") and not steps:
        if tree.find(exp.Avg):
            from .analysis import number
            averages = [i for i,col in enumerate(tree.expressions) if col.find(exp.Avg) and i<len(rows[0])]
            values = [number(r[averages[0]]) for r in rows] if averages else []
            if values and None not in values and len(set(values))==1:
                steps.append("当前各组均值相同。请核对各组有效样本数、缺失数及取值范围，判断是否值得继续比较。")
            else:
                steps.append("各组平均值的差异是否受极端值影响？沿用原分组和业务口径，列出同一指标的最小值、平均值、最大值和有效样本数。")
        else:
            steps.append("保持上次的分组和筛选，比较各组记录数占总记录数的百分比，列出贡献最大的 5 组。")
    for name in dict.fromkeys(refs):
        m=models[name]
        for role in ("times","dims","metrics"):
            field=next((f for f in m[role] if f["name"] not in used and not
                        (role=="times" and re.search("birth|to_date|expires|出生|失效",f["name"],re.I))),None)
            if not field:
                continue
            key=f'{name}.{field["name"]}'
            if role=="times":
                steps.append(f"沿用上次的统计范围，按 {key} 逐月对比记录数，最后 12 个有数据的月份有什么变化？")
            if role=="dims":
                steps.append(f"沿用上次筛选，按 {key} 进一步拆分，记录数最多的 10 组是哪些？")
            if role=="metrics":
                steps.append(f"在相同范围内，{key} 的平均值、最小值与最大值是多少？")
        if len(steps)>=3:
            break
    if steps:
        data["followups"]=list(dict.fromkeys(steps))[:3]
