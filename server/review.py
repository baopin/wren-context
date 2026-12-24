"""Isolated review workspace. Only references existing immutable job results."""
import datetime as dt
import json
import logging
import os
import secrets
import time

from . import budgets, first_value as fv, follow, jobs, project_access as access, projects
from . import storage as s
from .storage import Problem

KIND="review_workspace"


def enabled(p):
    return os.getenv("WREN_REVIEW_LAB")=="1" and fv.enabled(p)


def identity(p):
    return [p["id"],p["active_release_id"],p.get("connection_revision"),p.get("timezone")]


def text(b,k,size=100):
    v=b.get(k)
    if type(v)!=str or not v.strip() or len(v)>size or not v.isprintable():
        raise Problem("请填写有效的名称、范围或复核依据。")
    return v.strip()


def load(p):
    items=s.objects(KIND,project=p["id"])
    return items[0] if items else dict(id=p["id"],definitions={},active={},actions={},shares={},checks={},queue={},rules={})


def store(p,book,actor,action):
    # Commit the reminder transition and its audit record together. No rows,
    # free-text reasons or source credentials belong in the audit log.
    now=time.time()
    with s.db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT data FROM objects WHERE kind=? AND id=?",(KIND,p["id"])).fetchone()
        prior=json.loads(row[0])["queue"] if row else {}
        c.execute("INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)",
                  (KIND,p["id"],None,p["id"],json.dumps(book,ensure_ascii=False)))
        events=[("review."+action,p["id"])]
        for key,job in book["queue"].items():
            if job["status"]!=prior.get(key,{}).get("status"):
                event=job["status"]
                if event=="cancelled":
                    event+="."+job.get("cancel_code","invalid")
                events.append(("review.reminder."+event,key))
        events.extend(("review.reminder.expired",k) for k in prior.keys()-book["queue"].keys())
        c.executemany("INSERT INTO audit(at,user_id,action,target) VALUES(?,?,?,?)",
                      [(now,actor["id"],event,target) for event,target in events])


def lookup(values,key):
    if type(key)!=str or key not in values:
        raise Problem("对象不可用，请刷新。",404)
    return values[key]


def version(book,p,key):
    # Resolve exact, approved business aliases only.
    hits=[d for id in book["active"].values() for d in [book["definitions"][id]]
          if d["scope"]==identity(p) and key.casefold() in d["terms"]]
    if len(hits)!=1:
        raise Problem("未找到唯一的已批准指标，请核对名称和发布版本。",409)
    return hits[0]


def compile_plan(p,options):
    root=projects.path_for(p["id"],p["active_release_id"])
    return fv.make_plan(p,root,options,governed=True)


def checked_run(p,rid,owner,*,fresh=True):
    r=s.get("run",rid)
    plan=r.get("approved_display",{}).get("fixed",{})
    if (r["owner_id"]!=owner or r["project_id"]!=p["id"] or r.get("deleted") or
            not plan.get("definition") or r["status"]!="completed"):
        raise Problem("分析不可用。",404)
    if r.get("result",{}).get("expires_at",0)<=time.time():
        raise Problem("结果已过期。",410)
    if fresh and plan["binding"]!=identity(p):
        raise Problem("范围已变化，旧版只允许查看。",409)
    return dict(plan=plan,result=r["result"],record=r)


def can_read(p,uid,grant):
    with s.db() as c:
        row=c.execute("SELECT id,role FROM users WHERE id=?",(uid,)).fetchone()
    return bool(row and grant.get("role") and access.capabilities(p,dict(row))==grant)


def revoke_changed(p,actor):
    """Do not revive a link or queued reminder if a former grant is restored."""
    book=load(p)
    changed=False
    for share in book["shares"].values():
        if not share["revoked"] and (not can_read(p,share["owner"],share["sender"])
                                      or not can_read(p,share["recipient"],share["grant"])):
            share["revoked"]=True
            changed=True
    for job in book["queue"].values():
        if job["status"] in ("queued","ready") and not can_read(p,job["owner"],job["grant"]):
            job.update(status="cancelled",cancel_code="access",reason="授权已变化，需重新申请")
            changed=True
    if changed:
        store(p,book,actor,"access_revoked")


def request_plan(p,u,book,b):
    d=version(book,p,text(b,"term"))
    options=d["options"].copy()
    if b.get("top"):
        if b.get("parent"):
            raise Problem("不能修改上一轮的范围。")
        options["top"]=text(b,"top")
    previous=None
    root_id=None
    if b.get("parent"):
        old=checked_run(p,text(b,"parent"),u["id"])["plan"]
        if old["definition"]!=d["id"]:
            raise Problem("指标已改变，请重新确认范围。",409)
        options=old["selection"].copy()
        if options.get("top"):
            raise Problem("请先核实完整范围再继续拆分。",409)
        previous=old["scope"]
        root_id=old["root"]
        if options.get("second") or b.get("month") or b.get("watermark"):
            raise Problem("追问仅允许增加一个维度，不允许更改原始范围。",409)
        options["second"]=text(b,"second")
    elif b.get("second"):
        raise Problem("请先选择上一条分析。")
    elif options["kind"]=="period" and (b.get("month") or b.get("watermark")):
        options.update(month=text(b,"month"),watermark=text(b,"watermark"))
    plan=compile_plan(p,options)
    limit=min(3,budgets.current()["sql_candidates"])
    seen=[r for r in s.objects("run",owner=u["id"],project=p["id"])
          if root_id and r.get("approved_display",{}).get("fixed",{}).get("root")==root_id]
    if len(seen)>=limit:
        raise Problem("本次核查的查询额度已用完。保留已有证据，未执行新的拆分。",429)
    plan.update(definition=d["id"],revision=d["number"],metric_name=d["name"],binding=identity(p),
                selection=options,previous=previous,remaining=limit-len(seen),root=root_id,
                month=options.get("month"),watermark=options.get("watermark"),unit=d["unit"],
                approval_count=len(d["approvals"]))
    plan["scope"]+=f" · {d['name']} v{d['number']} · {d['unit']}"
    return plan


def dispatch(p,u,action,b):
    with s.LOCK:
        p=projects.access(p["id"],u)
        if not enabled(p) or not p.get("active_release_id"):
            raise Problem("该项目未启用隔离验证。",404)
        caps=access.require(p,u,module="modeling",write=True)
        if not caps["role"]:
            raise Problem("项目不可访问。",403)
        if u["role"] in ("project_api","organization_api") and action!="preview":
            raise Problem("该入口仅支持查看待审批计划。",403)
        if action=="retention":
            if u["role"]!="admin":
                raise Problem("仅管理员可设置组织保留期。",403)
            days=b.get("days")
            if type(days)!=int or not 1<=days<=s.retention()["result_days"]:
                raise Problem("保留期须为整数天，且不能超过平台上限。")
            org=access.organization_id(p)
            s.put("review_retention",dict(id=org,days=days),project=org)
            s.audit(u["id"],"review.retention."+str(days),org)
            return dict(days=days)
        if action in ("approve","rollback","rule","observe","expire","sources"):
            access.require(p,u,owner=True)
        book=load(p)
        if action=="state":
            purge(p,book,time.time())
            drain(p,book,time.time())
        out=handle(p,u,caps,book,action,b)
        if action not in ("preview","run","history","read","cause","sources"):
            store(p,book,u,action)
        return out


def handle(p,u,caps,book,action,b):
    uid=u["id"]
    now=time.time()
    defs,active=book["definitions"],book["active"]
    new_id=secrets.token_hex(12)
    binding=identity(p)
    if action=="state":
        # Recompute eligibility at read time; persisted observations are never self-authorizing.
        visible=[v for v in defs.values() if v["scope"]==binding and
                 (caps["role"]=="owner" or v["author"]==uid or v["id"] in active.values())]
        found=[]
        for item in book["checks"].values():
            if item["owner"]!=uid:
                continue
            try:
                checked_run(p,item["run"],uid)
            except Problem:
                continue
            view=item.copy()
            if item["expires"]<=now:
                view["status"]="expired"
            if item["definition"] not in active.values() or item["group"]!=fv.digest([item["definition"],uid,book["rules"].get(item["definition"])]):
                view["status"]="superseded"
            found.append(view)
        return dict(definitions=visible,owner=caps["role"]=="owner",findings=found,
                    policy=dict(days=s.result_days(p),maximum=s.retention()["result_days"]) if u["role"]=="admin" else None,
                    incoming=[v["id"] for v in book["shares"].values() if v["recipient"]==uid and not v["revoked"]],
                    actions=[v for v in book["actions"].values() if v["owner"]==uid],
                    queue=[v for v in book["queue"].values() if v["owner"]==uid],
                    shares=[v for v in book["shares"].values() if v["owner"]==uid])
    if action=="propose":
        if b.get("release")!=p["active_release_id"]:
            raise Problem("请刷新发布版本。",409)
        name=text(b,"name",60)
        key=name.casefold()
        old=active.get(key)
        if old!=b.get("base"):
            raise Problem("批准版已变化，请先比较新旧定义。",409)
        aliases=b.get("aliases",[])
        if not isinstance(aliases,list) or len(aliases)>12:
            raise Problem("同义词过多。")
        terms=sorted({key,*[text({"v":x},"v",60).casefold() for x in aliases]})
        options=b.get("options")
        plan=compile_plan(p,options)
        if (bool(options.get("filter"))!=bool(options.get("excluded")) or
                (options.get("filter") and options["kind"] not in ("sum","mean"))):
            raise Problem("仅均值或总额可设置排除条件，字段和值必须完整。")
        if bool(options.get("where_field"))!=bool(options.get("where_value")) or (
                options.get("deduct") and options["kind"]!="sum"):
            raise Problem("筛选字段和值须完整，扣减仅支持总额。")
        if options.get("top") or (options.get("paired") and options["kind"]!="rate"):
            raise Problem("定义必须覆盖全量。只有比例可同时列示数值均值。")
        if options.get("second"):
            raise Problem("定义只保留一个维度，后续可以继续拆分。")
        if b.get("source"):
            original=checked_run(p,text(b,"source"),uid)
            if original["plan"]["definition"]!=old:
                raise Problem("纠错来源与当前定义不一致。",409)
        item=dict(id=new_id,author=uid,name=name,key=key,terms=terms,unit=text(b,"unit",24),
                  reason=text(b,"reason",300),base=old,scope=binding,options=options,
                  source=b.get("source"),description=plan["scope"],state="draft",created=now,
                  number=1+max([v["number"] for v in defs.values() if v["key"]==key] or [0]))
        defs[new_id]=item
        return item
    if action in ("approve","rollback"):
        d=lookup(defs,b.get("id"))
        key=d["key"]
        if d["scope"]!=binding or active.get(key)!=b.get("base"):
            raise Problem("范围或当前定义已变化。",409)
        if action=="approve":
            if d["state"]!="draft" or d["base"]!=active.get(key):
                raise Problem("草稿失效，请基于最新版本修订。",409)
        elif d["state"]!="superseded":
            raise Problem("只能恢复此前批准的同范围定义。",409)
        if any(r["status"] not in jobs.FINAL and r["status"]!="clarifying" for r in s.objects("run",project=p["id"])):
            raise Problem("已有分析正在执行，请在完成后再更新定义。",409)
        if any(set(defs[i]["terms"]) & set(d["terms"]) for k,i in active.items()
               if k!=key and defs[i]["scope"]==binding):
            raise Problem("同义词与已批准定义冲突，请先区分口径。",409)
        compile_plan(p,d["options"])
        if key in active:
            defs[active[key]]["state"]="superseded"
        active[key]=d["id"]
        d["state"]="approved"
        d.setdefault("approvals",[]).append(dict(by=uid,at=now,action=action))
        return d
    if action in ("preview","run"):
        if set(b)-{"term","parent","second","ticket","month","watermark","top"}:
            raise Problem("请重新确认范围，不能附加其他条件。")
        plan=request_plan(p,u,book,b)
        if action=="preview":
            return dict(status="pending_approval",plan=plan,ticket=fv.approval(u,p,caps,plan))
        if not b.get("ticket"):
            raise Problem("先预览并批准。",409)
        key=fv.approval(u,p,caps,plan,b["ticket"])
        plan["root"]=plan["root"] or key
        run=jobs.create_run(p,u,dict(mode="query",question=plan["question"],sql=plan["sql"],
            expected_release_id=p["active_release_id"],idempotency_key=key),approved_display={"fixed":plan})
        return dict(id=run["id"],status=run["status"])
    if action=="history":
        return [dict(id=r["id"],status=r["status"],created=r["created_at"],plan=plan,
                     stale=plan["binding"]!=binding or plan["definition"] not in active.values(),
                     available=r.get("result",{}).get("expires_at",0)>now)
                for r in s.objects("run",owner=uid,project=p["id"]) if not r.get("deleted")
                and (plan:=r.get("approved_display",{}).get("fixed",{})).get("definition")]
    if action=="sources":
        target_id=text(b,"target")
        if target_id.isdigit():
            with s.db() as c:
                match=c.execute("SELECT internal FROM workspace_ids WHERE kind='project' AND number=?",(target_id,)).fetchone()
            if not match:
                raise Problem("找不到候选项目。",404)
            target_id=match[0]
        target=projects.access(target_id,u)
        access.require(target,u,owner=True)
        if (not enabled(target) or not target.get("active_release_id") or target["id"]==p["id"]
                or access.organization_id(p)!=access.organization_id(target)):
            raise Problem("请使用同组织独立发布的候选项目。",409)
        impacts=[]
        runs=s.objects("run",project=p["id"])
        for i in active.values():
            d=defs[i]
            try:
                candidate=compile_plan(target,d["options"])
                state="需重新确认" if candidate["scope"]==d["description"] else "规则或范围变化"
            except Problem:
                state="不兼容，禁止沿用"
            impacts.append(dict(metric=d["name"],status=state,reports=sum(
                x.get("approved_display",{}).get("fixed",{}).get("definition")==i for x in runs)))
        return dict(impacts=impacts,current=binding,candidate=identity(target),switch=False)
    if action=="expire":
        return purge(p,book,now)
    if action=="rule":
        d=version(book,p,text(b,"term"))
        if d["options"]["kind"]!="period":
            raise Problem("只允许检查完整周期的记录数。")
        rule=follow.policy(b)
        book["rules"][d["id"]]=rule
        return rule
    if action=="read":
        share=lookup(book["shares"],b.get("share"))
        if (share["recipient"]!=uid or share["revoked"] or share["expires"]<=now or
                share["grant"]!=caps or not can_read(p,share["owner"],share["sender"])):
            raise Problem("分享不可用。",403)
        r=checked_run(p,share["run"],share["owner"])
        data=r["result"]
        return dict(plan=r["plan"],columns=[v["name"] for v in data["columns"]],rows=data["rows"],
                    notes=data.get("analysis",{}).get("notes",[]))
    if action=="revoke":
        share=lookup(book["shares"],b.get("share"))
        if share["owner"]!=uid:
            raise Problem("不可撤销。",403)
        share["revoked"]=True
        return dict(revoked=True)
    if action=="drain":
        return drain(p,book,now)
    if action=="cancel":
        job=lookup(book["queue"],b.get("id"))
        if job["owner"]!=uid:
            raise Problem("不可取消。",403)
        if job["status"]!="queued":
            raise Problem("提醒状态已变化，请刷新。",409)
        job.update(status="cancelled",cancel_code="manual",reason="本人取消")
        return job
    if action not in ("cause","share","queue","observe","assign","review"):
        raise Problem("未知操作。",404)
    r=checked_run(p,text(b,"run"),uid)
    plan=r["plan"]
    ref=plan["definition"]
    if ref not in active.values():
        raise Problem("已有新版，请先重算。",409)
    if action=="cause":
        from . import exploration
        models=exploration.snapshot(str(projects.path_for(p["id"],binding[1])),binding[2],binding[1])[1]
        return follow.evidence_gap(plan,text(b,"field"),models[plan["selection"]["model"]]["fields"])
    if action=="share":
        recipient=text(b,"recipient")
        with s.db() as c:
            actor=c.execute("SELECT id,role FROM users WHERE name=?",(recipient,)).fetchone()
        if not actor or actor["id"]==uid:
            raise Problem("接收者不可用。",403)
        grant=access.capabilities(p,dict(actor))
        if grant["role"] not in ("owner","contributor") or access.ROLES.index(grant["role"])<access.ROLES.index(caps["role"]):
            raise Problem("接收者权限不足。",403)
        record=dict(id=new_id,recipient=actor["id"],owner=uid,run=b["run"],revoked=False,
                    expires=min(now+86400,r["result"]["expires_at"]),grant=grant,sender=caps)
        book["shares"][new_id]=record
        return record
    if action=="queue":
        job=dict(id=new_id,run=b["run"],owner=uid,binding=binding,grant=caps,status="queued",
                 due=now+follow.number(b,"delay",86400),definition=ref)
        book["queue"][new_id]=job
        return job
    if action=="observe":
        rule=lookup(book["rules"],ref)
        group=fv.digest([ref,uid,rule])
        key=fv.digest([group,plan["month"]])
        if plan["selection"].get("second"):
            raise Problem("请用原批准维度检查。")
        through=text(b,"through")
        try:
            if dt.date.fromisoformat(through).isoformat()!=through:
                raise ValueError
        except ValueError:
            raise Problem("请提供有效同步日期。")
        item=follow.observe(book["checks"],key,group,rule,r["record"],plan,now,through)
        item.update(owner=uid,definition=ref)
        return item
    if action=="assign":
        try:
            date=dt.date.fromisoformat(text(b,"date"))
        except ValueError:
            raise Problem("请选择复核日期。")
        if not any(x["run"]==b["run"] and x["status"]=="hit" and x["expires"]>now
                   and x["group"]==fv.digest([ref,uid,book["rules"].get(ref)]) for x in book["checks"].values()):
            raise Problem("请先选择有效的发现。")
        item=dict(id=new_id,owner=uid,who=text(b,"who"),date=str(date),target=ref,
                  measure=text(b,"measure",250),run=b["run"])
        book["actions"][new_id]=item
        return item
    item=lookup(book["actions"],b.get("id"))
    if item["owner"]!=uid or ref!=item["target"]:
        raise Problem("行动或指标版本不一致。",409)
    before=checked_run(p,item["run"],uid)
    if plan["selection"].get("second"):
        raise Problem("请使用相同分组维度。")
    result=follow.review(before,r,text(b,"external",250))
    item.setdefault("reviews",[]).append(dict(at=now,run=b["run"],**result))
    return result



def drain(p,book,now):
    # In-app reminder only. No SQL, external message or result copy.
    for job in book["queue"].values():
        if job["status"] not in ("queued","ready"):
            continue
        try:
            code="access"
            if not can_read(p,job["owner"],job["grant"]):
                raise Problem("权限已变化")
            code="scope"
            if job["binding"]!=identity(p) or job["definition"] not in book["active"].values():
                raise Problem("定义或范围已变化")
            if job["due"]>now:
                continue
            code="result"
            checked_run(p,job["run"],job["owner"])
            job.update(status="ready",reason="可在站内复核原结果")
        except Problem as error:
            job.update(status="cancelled",cancel_code=code,reason=error.message)
    return dict(sent=0,queries=0)


def tick(now):
    """Only inspect local state. Never submit a query or deliver externally."""
    with s.db() as c:
        due=c.execute("""SELECT id FROM objects WHERE kind=? AND EXISTS (
            SELECT 1 FROM json_each(objects.data,'$.queue') AS q
            WHERE json_extract(q.value,'$.status')='queued'
            AND json_extract(q.value,'$.due')<=?)""",(KIND,now)).fetchall()
    for row in due:
        with s.LOCK:
            try:
                p=s.get("project",row["id"])
            except Problem:
                continue
            book=load(p)
            if not enabled(p) or p.get("archived") or not p.get("active_release_id"):
                for job in book["queue"].values():
                    if job["status"] in ("queued","ready"):
                        job.update(status="cancelled",cancel_code="disabled",reason="复核功能已停用")
            else:
                drain(p,book,now)
            store(p,book,{"id":"system"},"due")


def maintain(stop):
    while not stop.wait(5):
        try:
            s.sweep()
            tick(time.time())
        except Exception as exc:
            logging.getLogger(__name__).error("Review maintenance failed: %s",type(exc).__name__)


def purge(p,book,now,runs=None):
    if runs is None:
        runs={r["id"] for r in s.objects("run",project=p["id"]) if not r.get("deleted")
              and r.get("result",{}).get("expires_at",0)>now}
    removed=0
    for kind in ("shares","queue","checks","actions"):
        for key,value in list(book[kind].items()):
            dependencies={value["run"]}|{x["run"] for group in ("history","reviews") for x in value.get(group,[])}
            if not dependencies<=runs or (kind=="shares" and value["expires"]<=now):
                del book[kind][key]
                removed+=1
    return dict(removed=removed)
