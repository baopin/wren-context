import os,json,time,secrets,threading,subprocess,signal
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .storage import DATA,ROOT,Problem,get,put,objects,secret,LOCK
from .projects import path_for,validate_query_scope
from . import budgets,knowledge_retrieval,embeddings
from .calendar_scope import resolve_calendar
from . import agent_memory, home
POOL=ThreadPoolExecutor(max_workers=sum(budgets.LIMITS[k][2] for k in ("active_tasks","queue")))
SLOTS=threading.Condition()
CLARIFICATION_LOCK=threading.Lock()
running_count=0
PROCS={}
FINAL={"completed","failed","cancelled","expired"}

def event(run,stage,*,memory_update=None,**payload):
    from .storage import db
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT data FROM objects WHERE kind='run' AND id=?",(run,)).fetchone()
        if not row:return
        r=json.loads(row[0])
        if r["status"] in FINAL:return
        if stage=="completed" and memory_update is not None:
            revision, content, memory_only = memory_update
            applied = agent_memory.update(c, r["owner_id"], r["project_id"], revision, content)
            if memory_only:
                payload["result"]["overview"] = ("已更新此项目的记忆。" if applied
                                                 else "记忆已发生变化，请重新提出这次记忆请求。")
        n=len(r.get("events",[]))+1
        r.setdefault("events",[]).append({"run_id":run,"event_id":n,"type":stage,"timestamp":time.time(),"payload":{k:v for k,v in payload.items() if k!="result"}})
        r["status"]=stage
        for key in ["error","result","clarification","clarification_options","evidence","continuation_id","usage"]:
            if key in payload:r[key]=payload[key]
        if "result" in payload:r["trace_kind"]=trace_kind(r,payload["result"])
        r["updated_at"]=time.time()
        c.execute("UPDATE objects SET data=? WHERE kind='run' AND id=?",(json.dumps(r,ensure_ascii=False),run))

def provider_status(config):
    if not all(config.get(k) for k in ("base_url","model","api_key")):
        return {"state":"unconfigured"}
    check=config.get("last_check") or {}
    if not check or check.get("revision")!=config.get("revision"):
        return {"state":"untested"}
    return {k:v for k,v in check.items() if k in ("state","checked_at","error_code")}

def model_config(profile=None):
    c=home.profiles().get(profile,{}) if profile and profile!="default" else secret("model")
    if not c.get("base_url") or not c.get("model") or not c.get("api_key"):raise Problem("管理员尚未配置模型服务。可先使用 SQL 查询。",409,"model_not_configured")
    return c

def context(root,question,embedding=None):
    from wren.context import build_json,load_instructions
    root=Path(root)
    manifest=build_json(root)
    documents=knowledge_retrieval.files(root)
    raw,selected,method=knowledge_retrieval.select(root,question,manifest,load_instructions(root),documents,embedding)
    evidence=[]
    for file in sorted(root.rglob("*")):
        if not file.is_file() or file.is_symlink() or "target" in file.relative_to(root).parts:continue
        ref=file.relative_to(root).as_posix()
        schema=(ref.startswith(("models/","views/","cubes/")) or ref=="relationships.yml") and file.suffix in (".yml",".sql")
        if schema or ref in selected:
            text=file.read_text() if schema else documents[ref]
            evidence.append({"source_ref":ref,"kind":"schema" if schema else "rule","state":"provided",
                "retrieved":True,"retrieval_method":method,"verification":"unverified","excerpt":text[:1500]})
    return raw,evidence

def call_model(c,messages,usage_sink=None):
    import httpx
    base=c["base_url"].rstrip("/")
    if not base.startswith(("http://","https://")):raise Problem("模型地址必须为 HTTP(S)")
    options={"temperature":0,"max_tokens":2000}
    effort=c.get("effort")
    if home.native_deepseek_flash(c):
        if effort:
            options.update(max_tokens=16384, thinking={"type":"enabled"})
            # DeepSeek maps a literal xhigh to high. Its highest native setting is max.
            if effort=="xhigh":
                effort="max"
        else:
            options.update(max_tokens=4096, thinking={"type":"disabled"})
    if effort:
        options["reasoning_effort"]=effort
    try:
        with httpx.Client(timeout=c.get("timeout_seconds",60),follow_redirects=False,trust_env=False) as client:
            resp=client.post(base+"/chat/completions",headers={"Authorization":"Bearer "+c["api_key"]},json={"model":c["model"],"messages":messages,**options,"response_format":{"type":"json_object"}})
    except httpx.TimeoutException as exc:
        raise Problem("模型服务请求超时",504,"model_timeout") from exc
    except httpx.RequestError as exc:
        raise Problem("模型服务连接失败",502,"model_connection") from exc
    if resp.status_code>=400:raise Problem("模型服务请求失败（HTTP "+str(resp.status_code)+"）",502,"model_error")
    try:
        payload=resp.json()
        if usage_sink is not None:usage_sink.update(home.usage(payload))
        text=payload["choices"][0]["message"]["content"]
        if text.startswith("```"):text="\n".join(text.splitlines()[1:-1])
        return json.loads(text)
    except Exception:raise Problem("模型未返回约定的 JSON 结构",502,"model_contract")

def create_run(project,u,body,*,calendar_at=None,bundle=None,approved_display=None,activity_source="web"):
    with LOCK:return _create_run(project,u,body,calendar_at,bundle=bundle,approved_display=approved_display,activity_source=activity_source)

def lookup_request(project, actor, key):
    if not isinstance(key, str) or not key.strip() or len(key)>200:
        raise Problem("请求标识无效。")
    return next((r for r in objects("run",owner=actor["id"],project=project["id"])
                 if r.get("idempotency_key")==key), None)


def _create_run(project,u,body,calendar_at,*,bundle=None,approved_display=None,activity_source="web"):
    p=project
    if not p.get("active_release_id"):raise Problem("项目尚未发布",409)
    mode=body.get("mode","ask")
    if mode not in ["ask","query","plan","validate"]:raise Problem("不支持的运行模式")
    home_mode=body.get("home_mode")
    key = body.get("idempotency_key")
    if key is not None:
        from .first_value import digest
        old = lookup_request(p,u,key)
        fingerprint = digest([body, activity_source, p["active_release_id"], p.get("connection_revision"), p.get("timezone")])
        if old:
            if old.get("deleted") or old.get("request_digest")!=fingerprint:
                raise Problem("请求标识已使用，请核对原任务和当前版本。",409,"request_conflict")
            return old
    if p.get("project_type")=="classic" and home_mode=="agent":
        raise Problem("Classic 项目不支持智能体模式")
    profile=body.get("model_profile","default")
    effort=body.get("effort")
    skill=body.get("skill")
    if not isinstance(profile,str) or (profile!="default" and home_mode!="agent"):
        raise Problem("只有智能体可选择已配置的模型")
    if skill is not None and (home_mode!="agent" or not isinstance(skill,str)):
        raise Problem("未知的分析技能")
    custom_skill=None
    if skill and skill not in home.SKILLS:
        custom_skill=home.custom_skills(p["id"]).get(skill) or home.custom_skills().get(skill)
    if skill in home.SKILLS and not home.builtin_skills(p["id"])[skill]:
        raise Problem("分析技能不存在或已停用")
    if skill and skill not in home.SKILLS and (not custom_skill or not custom_skill["enabled"]):
        raise Problem("分析技能不存在或已停用")
    model=model_config(profile).copy() if mode=="ask" else None
    embedding_id=body.get("embedding_profile")
    if embedding_id is not None:
        if mode!="ask" or not home_mode:
            raise Problem("Embedding 仅用于首页问答")
        model["embedding"]=embeddings.config(embedding_id)
    if effort is not None:
        if not model or not home.supports_effort(model) or effort not in home.EFFORTS:
            raise Problem("所选模型不支持该推理档位")
        model["effort"]=effort
    if home_mode not in (None,"adhoc","interactive","agent"):
        raise Problem("不支持的提问模式")
    if mode!="ask" and home_mode is not None:
        raise Problem("只有自然语言提问可以选择分析模式")
    attachment=body.get("attachment")
    if attachment is not None and (mode!="ask" or home_mode!="agent" or
            not isinstance(attachment,str) or len(attachment.encode("utf-8"))>32768):
        raise Problem("智能体的文本附件不能超过 32 KiB")
    attachments=body.get("attachments")
    if attachments is not None:
        if home_mode!="agent" or attachment is not None:raise Problem("只有智能体支持提交文本附件")
        attachments=home.validated_attachments(attachments)
    if skill=="uploaded-files" and not (attachment or attachments):
        raise Problem("请先添加参考文件")
    review=home_mode=="agent" and body.get("review") is True
    if body.get("expected_release_id") and body["expected_release_id"]!=p["active_release_id"]:raise Problem("上下文已更新，请先确认切换版本",409,"context_changed")
    active=[r for r in objects("run") if r["status"] not in FINAL and r["status"]!="clarifying"]
    budget=budgets.current()
    from .first_value import enabled
    fixed=bool((approved_display or {}).get("fixed"))
    pilot=fixed or (enabled(p) and activity_source=="web" and (home_mode or approved_display))
    if pilot:
        from . import project_access
        permission=project_access.require(p,u,module="modeling")
        if not fixed and not permission["knowledge"]:
            raise Problem("请使用按字段分析，当前权限不允许将知识上下文用于问答。",403)
        if not p.get("sample_dataset") and (attachments or attachment or embedding_id or skill or body.get("scope")):
            raise Problem("隔离试点仅开放问题与授权字段，请移除附件、技能、范围或向量模型。",403)
        if any(item["project_id"]==p["id"] for item in active) or any(
                proc.poll() is None and item["project_id"]==p["id"] and item["status"] not in ("completed","clarifying")
                for item in objects("run",project=p["id"]) if (proc:=PROCS.get(item["id"])) is not None):
            raise Problem("当前项目还有任务正在运行，请等待任务结束。",429)
        budget={**budget,"statement_seconds":min(10,budget["statement_seconds"]),
                "active_seconds":min(45,budget["active_seconds"]),"sql_candidates":min(3,budget["sql_candidates"])}
        if bundle and len(bundle.get("panels",[]))>3:
            raise Problem("本次最多执行三条查询。")
        if mode=="ask" and not p.get("sample_dataset"):
            review=True
    if len(active)>=budget["active_tasks"]+budget["queue"]:raise Problem("任务队列已满",429,"queue_full")
    cid=body.get("conversation_id")
    if cid:
        conv=get("conversation",cid)
        if conv["owner_id"]!=u["id"] or conv["project_id"]!=p["id"]:raise Problem("会话不可访问",404)
        if home_mode and conv.get("home_mode") and conv["home_mode"]!=home_mode:
            raise Problem("本讨论串已固定提问模式，请新建讨论串切换",409,"mode_locked")
    else:
        cid=secrets.token_hex(12);conv={"id":cid,"owner_id":u["id"],"project_id":p["id"],"title":str(body.get("question") or "SQL 查询")[:50],"created_at":time.time()}
        put("conversation",conv,u["id"],p["id"])
    prior=sorted(objects("run",owner=u["id"],project=p["id"]),key=lambda r:r["created_at"])
    previous=[{"question":r.get("question"),"sql":r.get("result",{}).get("sql"),"time_ranges":r.get("time_ranges",[])} for r in prior if r["conversation_id"]==cid and r["status"]=="completed" and not r.get("result",{}).get("review_required")][-4:] if home_mode!="adhoc" else []
    if any(r["release_id"]!=p["active_release_id"] for r in prior if r["conversation_id"]==cid and not r.get("deleted")):
        raise Problem("上下文版本已变化，请新建会话",409,"context_changed")
    scope=validate_query_scope(p["id"],p["active_release_id"],body.get("scope")) if mode=="ask" else None
    rid=secrets.token_hex(12)
    question=str(body.get("question",""))[:5000]
    created_at=time.time()
    timezone=p.get("timezone","UTC")
    as_of,time_ranges=resolve_calendar(question,created_at if calendar_at is None else calendar_at,timezone)
    run={"scope":scope,"as_of":as_of,"time_ranges":time_ranges,"calendar_at":created_at if calendar_at is None else calendar_at,"budget":budget,"id":rid,"owner_id":u["id"],"project_id":p["id"],"release_id":p["active_release_id"],"conversation_id":cid,"mode":mode,"question":question,"sql":str(body.get("sql",""))[:50000],"status":"queued","created_at":created_at,"events":[],"idempotency_key":key,"history":previous,"connection_revision":p.get("connection_revision"),"model_revision":model.get("revision") if model else None,"timezone":timezone}
    if key is not None:
        run["request_digest"]=fingerprint
    run.update(activity_source=activity_source,activity_action="Follow up asking" if body.get("conversation_id") else "Create")
    if mode=="ask" and p.get("sample_dataset"):
        run["sample_dataset"]=p["sample_dataset"]
        run["sample_knowledge_version"]=p.get("sample_knowledge_version",0)
    if mode=="ask" and p.get("response_language"):
        run["response_language"]=p["response_language"]
    if home_mode:
        run.update(home_mode=home_mode,review=review,model_profile=profile,model_name=model["model"],effort=effort,skill=skill)
    if (home_mode=="agent" and not skill and not attachment and not attachments
            and not (pilot and not p.get("sample_dataset")) and home.builtin_skills(p["id"])["analyze-data"]
            and home.requests_analysis_skill(question)):
        run["skill"]="analyze-data"
    if home_mode=="agent" and u["role"]!="organization_api":
        run["private_memory"]=True
    if custom_skill:
        run["skill_context"]=custom_skill["content"]
    if pilot:
        run["first_stage"]=True
        run["pilot_grant"]=permission
        if embedding_id is not None and p.get("sample_dataset"):
            from .first_value import digest
            model["embedding"]={**model["embedding"],"keyword_on_timeout":True,
                                "access_digest":digest([p["id"],u["id"],permission,p.get("connection_revision")])}
        run["review"]=review
    if approved_display:
        if fixed:
            run["fixed_analysis"]=True
        run["approved_display"]=approved_display
        if approved_display.get("analysis_mode"):
            run["sample_dataset"]=p.get("sample_dataset")
            run["model_profile"]=approved_display.get("profile","default")
            run["model_revision"]=approved_display.get("revision")
            run["response_language"]=p.get("response_language")
            try:
                current=model_config(run["model_profile"])
                if current.get("revision")==run["model_revision"]:
                    model=current.copy()
            except Problem:
                pass
    if bundle:
        run["home_bundle"]=bundle
    if attachment:
        run["attachment"]=attachment
    if attachments:
        run["attachments"]=attachments
        run["attachment_names"]=[item["name"] for item in attachments]
    if embedding_id is not None:
        run.update(embedding_profile=embedding_id,embedding_name=model["embedding"]["model"])
    if home_mode and not conv.get("home_mode"):
        conv["home_mode"]=home_mode
        put("conversation",conv,u["id"],p["id"])
    put("run",run,u["id"],p["id"])
    POOL.submit(execute,rid,p["data_source"],secret("conn:"+p["id"]),model)
    return run

def execute(rid,source,conn,model=None):
    global running_count
    run=get("run",rid)
    budget=run.get("budget") or budgets.current()
    with SLOTS:
        while running_count >= budgets.current()["active_tasks"]:
            if get("run",rid)["status"] in FINAL:return
            remaining=run["created_at"]+budget["queue_seconds"]-time.time()
            if remaining<=0:
                event(rid,"expired",error={"code":"queue_timeout","message":"排队超时，请重试"})
                return
            SLOTS.wait(min(remaining,0.25))
        running_count+=1
    try:_execute(rid,source,conn,model)
    except Exception:
        event(rid,"failed",error={"code":"worker_failed","message":"任务执行器异常，已停止本次任务"})
    finally:
        proc=PROCS.pop(rid,None)
        if proc and proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=3)
            except Exception:
                try:os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=2)
                except Exception:pass
        (DATA/"runs"/rid/"input.json").unlink(missing_ok=True)
        try:
            if get("run",rid).get("deleted"):
                from .storage import delete
                import shutil
                delete("run",rid);shutil.rmtree(DATA/"runs"/rid,ignore_errors=True)
        except Problem:pass
        with SLOTS:
            running_count-=1
            SLOTS.notify_all()

def pilot_valid(r):
    if not r.get("first_stage"):
        return True
    from . import storage,projects,project_access,first_value
    try:
        with storage.db() as c:
            actor=c.execute("SELECT id,role FROM users WHERE id=?",(r["owner_id"],)).fetchone()
        if not actor:
            return False
        current=projects.access(r["project_id"],dict(actor))
        plan=(r.get("approved_display") or {}).get("fixed") or {}
        if plan.get("definition"):
            from . import review
            if not review.enabled(current) or plan["definition"] not in review.load(current)["active"].values():
                return False
        return (first_value.enabled(current) and project_access.capabilities(current,dict(actor))==r["pilot_grant"]
                and current.get("active_release_id")==r["release_id"]
                and current.get("timezone","UTC")==r["timezone"]
                and current.get("connection_revision")==r["connection_revision"])
    except Problem:
        return False


def _execute(rid,source,conn,model=None):
    r=get("run",rid)
    if r["status"] in FINAL:return
    budget=r.get("budget") or budgets.current()
    if time.time()-r["created_at"]>budget["queue_seconds"]:event(rid,"expired",error={"code":"queue_timeout","message":"排队超时，请重试"});return
    if not pilot_valid(r):
        event(rid,"failed",error={"code":"context_changed","message":"权限、范围或版本已变化，请重新审核。"})
        return
    work=DATA/"runs"/rid;work.mkdir(parents=True,exist_ok=True)
    spec={**r,"root":str(path_for(r["project_id"],r["release_id"])),"source":source,"connection":conn,"work":str(work),"model_config":model}
    spec["analysis_deadline"]=time.monotonic()+budget["active_seconds"]-3
    from .storage import atomic
    atomic(work/"input.json",json.dumps(spec,ensure_ascii=False))
    env={**os.environ,"PYTHONPATH":str(ROOT/"vendor")+":"+str(ROOT),"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","RAYON_NUM_THREADS":"2"}
    command=[str(ROOT/"scripts/python"),"-m","server.worker",str(work/"input.json")]
    with (work/"worker.log").open("w") as log:
        proc=subprocess.Popen(command,env=env,cwd=ROOT,stdout=log,stderr=log,start_new_session=True)
        PROCS[rid]=proc;deadline=time.monotonic()+budget["active_seconds"]
        if get("run",rid)["status"]=="cancelled":
            # Close the gap between cancellation and registering a newly started worker.
            try:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
        while proc.poll() is None:
            state=get("run",rid)
            statement_expired=(state["status"]=="executing" and
                               time.time()-state["updated_at"]>=budget["statement_seconds"])
            revoked=not pilot_valid(r)
            if state["status"]=="cancelled" or statement_expired or revoked or time.monotonic()>deadline:
                try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=3)
                except Exception:
                    try:os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=2)
                    except Exception:pass
                if revoked:event(rid,"failed",error={"code":"context_changed","message":"权限、范围或版本已变化，已停止本次任务。"})
                elif statement_expired:event(rid,"failed",error={"code":"statement_timeout","message":"数据库语句超过执行时限"})
                elif get("run",rid)["status"]!="cancelled":event(rid,"failed",error={"code":"deadline","message":"任务超过主动执行时间预算"})
                break
            time.sleep(.2)
        (work/"input.json").unlink(missing_ok=True)
        PROCS.pop(rid,None)
        now=get("run",rid)
        if now["status"] not in FINAL and now["status"]!="clarifying":
            event(rid,"failed",error={"code":"worker_failed","message":"执行进程意外结束，请查看管理员诊断"})

def cancel(rid):
    with CLARIFICATION_LOCK:
        r=get("run",rid)
        if r["status"] not in FINAL:event(rid,"cancelled")
        p=PROCS.get(rid)
        if p:
            try:os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError:pass
        return get("run",rid)

def resume(rid,answer,u,project,*,skip=False):
    if not skip and (not isinstance(answer,str) or not answer.strip()):
        raise Problem("请填写澄清答案")
    with LOCK,CLARIFICATION_LOCK:
        r=get("run",rid)
        if r["status"]!="clarifying":raise Problem("当前任务不等待澄清",409)
        if time.time()-r["updated_at"]>900:
            event(rid,"expired")
            raise Problem("澄清已过期",409)
        project=get("project",project["id"])
        if r["release_id"]!=project.get("active_release_id"):
            raise Problem("上下文版本已变化，请新建会话",409,"context_changed")
        if skip and r.get("home_mode") not in ("interactive","agent"):
            raise Problem("此提问模式不能跳过澄清")
        detail=("用户选择跳过澄清。若有项目定义的默认口径，说明默认口径；否则仍需明确指出缺少什么，不要猜测。"
                if skip else "用户澄清："+answer.strip()[:1500])
        continuation=_create_run(project,u,{"mode":"ask","question":r["question"][:3400]+"\n"+detail,
            "conversation_id":r["conversation_id"],"expected_release_id":r["release_id"],"scope":r.get("scope"),"home_mode":r.get("home_mode"),"review":r.get("review"),"attachment":r.get("attachment"),"attachments":r.get("attachments"),"model_profile":r.get("model_profile","default"),"embedding_profile":r.get("embedding_profile"),"effort":r.get("effort"),"skill":r.get("skill")},r.get("calendar_at",r["created_at"]),activity_source=r.get("activity_source","web"))
        event(rid,"completed",clarification_resolved=True,continuation_id=continuation["id"])
        return continuation


def trace_kind(run, result):
    if run.get("skill") or run.get("home_bundle") or result.get("panels"):
        return "agent"
    return "chart" if result.get("chart_suggestion") else "answer"

def visible_run(r):
    r.pop("request_digest",None)
    r.pop("attachment",None)
    r.pop("attachments",None)
    r.pop("approved_display",None)
    r.pop("home_bundle",None)
    r.pop("skill_context",None)
    r.pop("private_memory",None)
    if r.get("result",{}).get("expires_at",time.time()+1)<time.time():
        r.pop("result",None);r["result_expired"]=True
    for e in r.get("events",[]):e.get("payload",{}).pop("result",None)
    return r
