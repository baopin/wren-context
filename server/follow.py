"""Checks on already computed aggregates. Never opens a connection or sends data."""
from decimal import Decimal
from .storage import Problem


def number(obj, name, maximum=10**12, minimum=0):
    value=obj.get(name)
    if type(value) not in (int,float) or not minimum<=value<=maximum:
        raise Problem("请检查阈值、样本量和时限。")
    return value


def policy(body):
    direction=body.get("direction")
    if direction not in ("up","down"):
        raise Problem("请选择增加或减少。")
    return dict(direction=direction,absolute=number(body,"absolute",minimum=1),
                percent=number(body,"percent",minimum=0.00001),minimum=number(body,"minimum",minimum=1),
                ttl=number(body,"ttl",86400*30,60),cooldown=number(body,"cooldown",86400*30),
                zero=body.get("zero") is True)


def totals(plan,data):
    if plan["kind"]!="period" or data.get("incomplete") or not data.get("rows") or data.get("truncated"):
        raise Problem("需要两期完整、可对账的记录数结果。",409)
    n=plan["axes"]
    rows=data["rows"]
    previous,current=(sum(row[i] for row in rows) for i in (n,n+1))
    if sum(row[n+2] for row in rows)!=current-previous:
        raise Problem("变化量未对平，停止检查。",409)
    return previous,current


def evaluate(previous,current,rule):
    sign=1 if rule["direction"]=="up" else -1
    delta=(current-previous)*sign
    if not previous and not rule["zero"]:
        return "unconfirmed"
    if (previous or current)<rule["minimum"]:
        return "insufficient"
    if delta<rule["absolute"]:
        return "normal"
    if previous and delta*100<Decimal(str(rule["percent"]))*previous:
        return "normal"
    return "hit"


def observe(book, key, group, rule, run, plan, now, through):
    """Same window updates in place. Older replays cannot reverse a correction."""
    previous,current=totals(plan,run["result"])
    latest=book.get(key)
    if latest and run["created_at"]<latest["observed"]:
        raise Problem("已有较新的回补结果。",409)
    expires=min(run["created_at"]+rule["ttl"],run["result"]["expires_at"])
    status=evaluate(previous,current,rule)
    if expires<=now:
        status="expired"
    elif through<plan["watermark"]:
        status="delayed"
    elif status=="normal" and latest and latest["status"] in ("hit","resolved"):
        status="resolved"
    elif status=="hit" and not latest and any(
            item["group"]==group and item["status"]=="hit" and item["expires"]>now
            and now-item["observed"]<rule["cooldown"] for item in book.values()):
        status="cooldown"
    history=list(latest["history"]) if latest else []
    if not latest or (latest["run"],latest["status"])!=(run["id"],status):
        history.append(dict(at=now,run=run["id"],status=status,previous=previous,current=current))
    item=dict(group=group,run=run["id"],observed=run["created_at"],expires=expires,through=through,
              previous=previous,current=current,status=status,history=history,month=plan["month"])
    book[key]=item
    return item


def score(events, labels):
    """Independent reviewers mark both event and no-event windows before replay."""
    if not labels or any(type(v) is not bool for v in labels.values()) or set(events)-labels.keys():
        raise Problem("缺少独立标记的窗口。")
    truth={k for k,v in labels.items() if v}
    found=set(events)
    hits=len(truth & found)
    enough=len(truth)>=20 and len(labels)-len(truth)>=20
    return dict(hits=hits,missed=len(truth-found),false=len(found-truth),
                sufficient=enough,passed=enough and hits>=0.8*len(truth) and hits>=0.8*len(found))


def review(before,after,context):
    a,b=(totals(x["plan"],x["result"])[1] for x in (before,after))
    if before["plan"]["month"]>=after["plan"]["month"]:
        raise Problem("复核期应晚于基准期。")
    return dict(before=a,after=b,delta=b-a,external=context,
                note="同期还可能有其他变化，无法仅凭前后差异确定措施的因果效果。")


def evidence_gap(plan, field, available):
    if field not in available:
        return dict(status="insufficient",scope=plan["scope"],queries=0,
                    reason="当前分析没有该字段，不能证明这个原因。请补充可关联的观测值、时间和关联键。")
    return dict(status="unconfirmed",scope=plan["scope"],queries=0,
                reason="可核对该字段的分布。相关性不能证明因果，请先排除样本和口径变化。")
