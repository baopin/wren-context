import os,json,time,secrets,hashlib,csv,io,zipfile,shutil,threading,logging
from pathlib import Path
from fastapi import FastAPI,Request,Body
from fastapi.responses import JSONResponse,StreamingResponse,Response
from . import storage as S,projects as P,runtime as R,jobs as J,settings_data,project_reset,account_deletion,organization_members as OM,organization_activity as OA,organization_api_keys as AK,project_access as A,project_api_history as AH
from . import modeling as M
from . import first_value as FV
from . import data_setup as DS, password_change, workspace_removal

app=FastAPI(title="Wren Context UI",version="1.0.0")
from .mcp_routes import router as mcp_router
app.include_router(mcp_router)
from .middleware import BodyLimitMiddleware
app.add_middleware(BodyLimitMiddleware)
@app.on_event("startup")
def startup():
    import fcntl
    app.state.service_lock=(S.DATA/'service.lock').open('a')
    try:fcntl.flock(app.state.service_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError('Only one API instance is supported for this data directory')
    from importlib.metadata import version
    if version("wrenai")!="0.18.0" or version("wren-core-py")!="0.8.2":raise RuntimeError("Pinned Wren runtime version mismatch")
    S.init();project_reset.recover();account_deletion.finish_cleanup();S.sweep(force=True)
    P.initialize_workspace_ids()
    for organization in P.organization_records():
        if not organization.get("default_removed"):
            P.ensure_default_project(organization)
    if os.getenv("WREN_REVIEW_LAB")=="1":
        from . import review
        app.state.review_stop=threading.Event()
        app.state.review_thread=threading.Thread(target=review.maintain,
            args=(app.state.review_stop,),name="review-maintenance",daemon=True)
        app.state.review_thread.start()
@app.on_event("shutdown")
def shutdown():
    if getattr(app.state,"review_thread",None):
        app.state.review_stop.set()
        app.state.review_thread.join()
        app.state.review_thread=None
    if hasattr(app.state,"service_lock"):app.state.service_lock.close()
@app.exception_handler(S.Problem)
async def problem(req,exc):return JSONResponse({"error":{"code":exc.code,"message":exc.message}},status_code=exc.status)
@app.middleware("http")
async def boundaries(req,call):
    if int(req.headers.get("content-length","0") or 0)>10*1024*1024:return JSONResponse({"error":{"code":"too_large","message":"请求超过 10 MiB"}},413)
    started_at,started_clock=time.time(),time.monotonic()
    try:
        response=await call(req)
    except S.Problem as e:
        response=JSONResponse({"error":{"code":e.code,"message":e.message}},e.status)
    except Exception:
        logging.getLogger(__name__).exception("Unhandled API error")
        response=JSONResponse({"error":{"code":"internal_error","message":"服务异常，请联系管理员并查看诊断"}},500)
    key=getattr(req.state,"api_key_actor",None)
    if key is not None:
        try:
            if 200<=response.status_code<300:
                AK.record_use(key["key_id"],key["key_kind"])
            AH.record(req,response.status_code,started_at,started_clock)
        except Exception:
            logging.getLogger(__name__).exception("Could not record API key usage")
    return response

def user(req,admin=False,write=False):return S.current(req,admin,write)
def project_api_actor(req,write=False,admin=False):
    authorization=req.headers.get("authorization")
    if authorization is None:
        return user(req,admin=admin,write=write)
    actor=AK.authenticate(authorization)
    req.state.api_key_actor=actor
    return actor

def project(req,pid,write=False,api_key=False):
    actor=project_api_actor(req,write=write) if api_key else user(req,write=write)
    if api_key:pid=AK.resolve_id(actor,"project",pid)
    record=P.access(pid,actor)
    req.state.api_history_project=record["id"]
    if write:A.require(record,actor,owner=True)
    return actor,record

def project_module(req,pid,module,write=False,api_key=False):
    actor,record=project(req,pid,api_key=api_key)
    if write:user(req,write=True)
    return actor,record,A.require(record,actor,module=module,write=write)


def project_view(value,record,actor):
    access=A.capabilities(record,actor)
    if access["role"]!="owner" or actor["role"]=="organization_api":
        value={key:item for key,item in value.items() if key not in ("members","member_roles","group_roles")}
    return {**value,"access":access}


def visible_project_run(run,actor):
    record=P.access(run["project_id"],actor)
    caps=A.capabilities(record,actor)
    if run.get("first_stage") and (not caps["modeling"] or not run.get("fixed_analysis") and not caps["knowledge"]):
        raise S.Problem("当前项目权限不足",403)
    run=J.visible_run(run)
    if not caps["modeling"] and run.get("result"):
        run["result"].pop("followups",None)
    def visible(item):
        key="knowledge" if item.get("source_ref","").startswith("knowledge/") else "modeling"
        return caps[key]
    if "evidence" in run:
        run["evidence"]=[item for item in run["evidence"] if visible(item)]
    for event in run.get("events",[]):
        details=event.get("payload",{})
        if "evidence" in details:
            details["evidence"]=[item for item in details["evidence"] if visible(item)]
    return run


def owned(req,kind,id,write=False,api_key=False):
    u=project_api_actor(req,write=write) if api_key else user(req,write=write)
    v=S.get(kind,id)
    if v["owner_id"]!=u["id"]:raise S.Problem("对象不可访问",404)
    if v.get("deleted"):raise S.Problem("对象不可访问",404)
    P.access(v["project_id"],u)
    req.state.api_history_project=v["project_id"]
    return u,v

def _web_request(req):
    return req.headers.get("sec-fetch-site") == "same-origin"


ATTEMPTS={}
@app.post("/api/auth/login")
def login(req:Request,body:dict=Body(...)):
    ip=req.client.host;now=time.time();times=[t for t in ATTEMPTS.get(ip,[]) if now-t<300]
    if len(times)>=20:raise S.Problem("登录尝试过于频繁，请稍后重试",429)
    ATTEMPTS[ip]=times+[now]
    token,u=S.login(str(body.get("name","")),str(body.get("password","")))
    ATTEMPTS.pop(ip,None)
    if _web_request(req):
        S.audit(u["id"],"web_login","")
    return session_response(req,token,u)


def session_response(req,token,payload):
    resp=JSONResponse(payload,headers={"Cache-Control":"no-store"})
    resp.set_cookie("wren_session",token,httponly=True,samesite="strict",
                    secure=req.headers.get("x-forwarded-proto",req.url.scheme)=="https",max_age=86400)
    return resp


@app.post("/api/auth/password")
def change_password(req:Request,body:dict=Body(...)):
    actor=user(req,write=True)
    token,csrf=password_change.change(actor,req.cookies["wren_session"],body)
    return session_response(req,token,{"ok":True,"csrf":csrf})

@app.get("/api/auth/me")
def me(req:Request):return user(req)

@app.get("/api/auth/profile")
def get_user_profile(req:Request):
    u = user(req)
    profile = next(iter(S.objects("user_profile", owner=u["id"])), {})
    return {"first_name": profile.get("first_name", ""), "last_name": profile.get("last_name", ""),
            "email": profile.get("email", settings_data.email_for_account(u))}

@app.patch("/api/auth/profile")
def save_user_profile(req:Request,body:dict=Body(...)):
    with S.LOCK:
        u = user(req,write=True)
        current = next(iter(S.objects("user_profile", owner=u["id"])), {})
        profile = {
            "id": u["id"],
            "first_name": settings_data.bounded_text(body.get("first_name", current.get("first_name", "")), 80, "名字"),
            "last_name": settings_data.bounded_text(body.get("last_name", current.get("last_name", "")), 80, "姓氏"),
        }
        if "email" in body:
            profile["email"] = settings_data.normalize_profile_email(body["email"])
        elif "email" in current:
            profile["email"] = current["email"]
        S.put("user_profile", profile, owner=u["id"])
    return {"first_name": profile["first_name"], "last_name": profile["last_name"],
            "email": profile.get("email", settings_data.email_for_account(u))}

@app.delete("/api/auth/account")
def delete_own_account(req:Request,body:dict=Body(default={})):
    with S.LOCK:
        actor=user(req,write=True)
        account_deletion.delete_account(actor,body.get("confirm"))
    response=JSONResponse({"ok":True})
    response.delete_cookie("wren_session")
    return response

@app.post("/api/auth/logout")
def logout(req:Request):
    user(req,write=True)
    with S.db() as c:c.execute("DELETE FROM sessions WHERE id=?",(hashlib.sha256(req.cookies.get("wren_session","").encode()).hexdigest(),))
    resp=JSONResponse({"ok":True});resp.delete_cookie("wren_session");return resp
@app.get("/api/auth/users")
def users(req:Request):
    user(req,True)
    with S.db() as c:return [dict(r) for r in c.execute("SELECT id,name,role FROM users")]
@app.post("/api/auth/users")
def add_user(req:Request,body:dict=Body(...)):
    u=user(req,True,True)
    oid=body.get("organization_id",A.DEFAULT_ORG)
    if not any(org["id"]==oid for org in P.organization_records()):raise S.Problem("组织不存在",404)
    with S.LOCK:
        v=S.user_add(body.get("name"),body.get("password"),body.get("role","analyst"))
        A.add_org_account(oid,v["id"])
        S.audit(u["id"],"create_user",v["id"])
    return v

@app.get("/api/live")
def live():return {"status":"alive"}
@app.get("/api/health")
def health():
    try:
        with S.db() as connection:connection.execute("SELECT count(*) FROM users").fetchone()
    except Exception:
        return JSONResponse({"status":"unavailable","code":"storage_unavailable"},503)
    return {"status":"ready","engine":"0.18.0","classic_product":"0.29.1","classic_ui":"0.32.2"}
@app.get("/api/capabilities")
def capabilities(req:Request):
    user(req);config=S.secret("model");status=J.provider_status(config);return {"model_name":config.get("model") if status["state"]!="unconfigured" else None,"engine":"0.18.0","sources":["duckdb",*[k for k in DS.sources.DRIVERS if DS.sources.available(k)]],"model_configured":status["state"]!="unconfigured","model_status":status,"limits":{"rows":1000,"bytes":5242880,**{k:v for k,v in J.budgets.current().items() if k in ("active_tasks","queue")}}}
@app.get("/api/organizations")
def organizations(req:Request):
    actor=user(req)
    return [{**org,"can_manage_members":OM.can_manage(org["id"],actor)} for org in P.organizations(actor)]

@app.post("/api/organizations")
def create_organization(req:Request,body:dict=Body(...)):
    u=user(req,True,True)
    return P.create_organization(body.get("name"),u["id"],body.get("timezone","Asia/Shanghai"))

@app.delete("/api/projects/{pid}")
def delete_project(req:Request,pid:str,body:dict=Body(...)):
    return workspace_removal.remove(user(req,write=True),body,pid=pid)


@app.delete("/api/organizations/{oid}")
def delete_organization(req:Request,oid:str,body:dict=Body(...)):
    return workspace_removal.remove(user(req,True,True),body,oid=oid)


@app.post("/api/organizations/{oid}/leave")
def leave_organization(req:Request,oid:str,body:dict=Body(...)):
    return workspace_removal.leave(oid,user(req,write=True),body)


@app.patch("/api/organizations/{organization_id}")
def rename_organization(req:Request,organization_id:str,body:dict=Body(...)):
    u=user(req,True,True)
    if "public_id" in body or "id" in body:raise S.Problem("ID 为只读字段",400,"readonly_id")
    return P.rename_organization(organization_id,body.get("name"),u["id"])

@app.get("/api/organizations/{oid}/groups")
def organization_groups(req:Request,oid:str):
    actor=user(req)
    OM.require(oid,actor)
    return {"groups":A.organization_groups(oid),"members":OM.directory(oid),
            "projects":OM.invitation_projects(oid,actor)}


@app.post("/api/organizations/{oid}/groups")
def create_organization_group(req:Request,oid:str,body:dict=Body(...)):
    actor=user(req,write=True)
    with S.LOCK:
        OM.require(oid,actor)
        return A.save_group(oid,body)


@app.patch("/api/organizations/{oid}/members/{uid}")
def update_organization_member(req:Request,oid:str,uid:str,body:dict=Body(...)):
    return OM.change_role(oid,uid,body.get("role"),user(req,write=True))


@app.post("/api/organizations/{oid}/invitations")
def invite_organization_member(req:Request,oid:str,body:dict=Body(...)):
    return OM.invite(oid, body.get("email"), user(req,write=True),
                     role=body.get("role","member"), grants=body.get("grants",{}))


@app.post("/api/organization-invitations/accept")
def accept_organization_invite(req:Request,body:dict=Body(...)):
    try:
        actor=user(req,write=True)
    except S.Problem as exc:
        if exc.code!="unauthenticated":raise
        actor=None
    return OM.accept(body.get("token"),body.get("password"),actor)


@app.get("/api/projects/{pid}/access-control")
def access_control(req:Request,pid:str):
    actor,record=project(req,pid)
    return A.snapshot(record,actor)


@app.put("/api/projects/{pid}/access-control/viewer-permissions")
def save_viewer_permissions(req:Request,pid:str,body:dict=Body(...)):
    with S.LOCK:
        actor,record=project(req,pid,True)
        if set(body)!=set(A.MODULES) or any(level not in ("read","none") for level in body.values()):
            raise S.Problem("查看者权限仅支持只读或无权限")
        record["viewer_permissions"]=body
        S.put("project",record,project=pid)
        S.audit(actor["id"],"update_project_access",pid)
        return A.snapshot(record,actor)


@app.put("/api/projects/{pid}/access-control/{subject}/{key}")
def save_project_grant(req:Request,pid:str,subject:str,key:str,body:dict=Body(...)):
    with S.LOCK:
        actor,record=project(req,pid,True)
        if subject not in ("members","groups") or "permission" not in body:
            raise S.Problem("无效的授权请求")
        A.update_grant(record,actor,subject,key,body["permission"])
        return A.snapshot(record,actor)


@app.get("/api/organizations/{oid}/api-keys")
def organization_api_keys(req:Request,oid:str):
    user(req,True)
    return AK.list_keys(oid)


@app.post("/api/organizations/{oid}/api-keys")
def create_organization_api_key(req:Request,oid:str,body:dict=Body(...)):
    result=AK.create(oid,body.get("name"),user(req,True,True))
    return JSONResponse(result,headers={"Cache-Control":"no-store"})


@app.delete("/api/organizations/{oid}/api-keys/{key_id}")
def revoke_organization_api_key(req:Request,oid:str,key_id:str):
    return AK.revoke(oid,key_id,user(req,True,True))


@app.get("/api/projects/{pid}/api-keys")
def project_api_keys(req:Request,pid:str):
    actor,record=project(req,pid)
    A.require(record,actor,owner=True)
    return AK.scoped_keys(pid)


@app.post("/api/projects/{pid}/api-keys")
def create_project_api_key(req:Request,pid:str,body:dict=Body(...)):
    actor,_=project(req,pid,write=True)
    result=AK.create_scoped_key(pid,body.get("name"),actor)
    return JSONResponse(result,headers={"Cache-Control":"no-store"})


@app.delete("/api/projects/{pid}/api-keys/{key_id}")
def revoke_project_api_key(req:Request,pid:str,key_id:str):
    actor,_=project(req,pid,write=True)
    return AK.revoke_scoped_key(pid,key_id,actor)


@app.get("/api/projects/{pid}/api-history")
def project_call_history(req:Request,pid:str,start:int,end:int):
    actor,record=project(req,pid)
    A.require(record,actor,owner=True)
    if start>=end or end-start>370*86400:
        raise S.Problem("请选择有效的日期范围")
    return AH.list_calls(pid,start,end)


@app.get("/api/projects/{pid}/api-history/{call_id}")
def project_call_detail(req:Request,pid:str,call_id:str):
    actor,record=project(req,pid)
    A.require(record,actor,owner=True)
    return AH.detail(pid,call_id)


@app.get("/api/projects")
def projects(req:Request):
    u=project_api_actor(req)
    return [project_view(P.status(p),p,u) for p in S.objects("project") if P.project_visible(p,u)]

@app.post("/api/projects")
def create_project(req:Request,body:dict=Body(...)):
    u=project_api_actor(req,write=True,admin=True)
    if u["role"]=="project_api":raise S.Problem("项目 API 密钥不能创建项目",403)
    default=u.get("organization_id",P.DEFAULT_ORGANIZATION["id"])
    organization=AK.resolve_id(u,"organization",body.get("organization_id",default))
    if u["role"]=="organization_api" and organization!=default:
        raise S.Problem("API 密钥无法访问该组织",403)
    with S.LOCK:
        return P.create(body.get("name"),body.get("data_source","postgres"),u["id"],organization,unique_name=True,
                        project_type=body.get("project_type","agent"),timezone=body.get("timezone","UTC"),
                        response_language=body.get("response_language",""))
@app.get("/api/projects/{pid}")
def get_project(req:Request,pid:str):
    actor,record=project(req,pid,api_key=True)
    access=A.capabilities(record,actor)
    value=P.browse(record["id"])
    if not access["modeling"]:
        value.update(models=[],views=[],cubes=[],relationships=[],project_yaml="",regression_yaml="")
    if not access["knowledge"]:
        value.update(knowledge=[],knowledge_folders=[],retrieval_settings={})
    return project_view(value,record,actor)
@app.get("/api/projects/{pid}/health")
def project_health(req:Request,pid:str):
    _,record=project(req,pid,api_key=True)
    return {**P.project_health(record["id"]),"model":J.provider_status(S.secret("model"))}

@app.patch("/api/projects/{pid}")
def update_project(req:Request,pid:str,body:dict=Body(...)):
    u,p=project(req,pid,True,api_key=True)
    pid=p["id"]
    if "public_id" in body or "id" in body:raise S.Problem("ID 为只读字段",400,"readonly_id")
    if u["role"]=="organization_api" and {"members","archived"} & body.keys():
        raise S.Problem("API 密钥不能更改项目成员或归档状态",403)
    with S.LOCK:
        p=P.access(pid,u,True)
        changes=settings_data.project_preferences(body)
        if "name" in body:
            changes["name"]=P.check_project_name(body["name"],p.get("organization_id","default"),pid)
        if "timezone" in body:
            from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
            try:ZoneInfo(str(body["timezone"]))
            except (ZoneInfoNotFoundError,ValueError):raise S.Problem("无效时区")
            changes["timezone"]=str(body["timezone"])
        if "members" in body:
            user(req,True,True)
            if not isinstance(body["members"],list) or any(not isinstance(uid,str) for uid in body["members"]):
                raise S.Problem("成员必须是数组")
            with S.db() as c:valid={r[0] for r in c.execute("SELECT id FROM users")}
            if not set(body["members"])<=valid:raise S.Problem("包含不存在的用户")
            changes["members"]=list(dict.fromkeys(body["members"]))
            if "member_roles" in p:
                changes["member_roles"]={uid:grant for uid,grant in p["member_roles"].items() if uid in changes["members"]}
        if "archived" in body:changes["archived"]=bool(body["archived"])
        changed=any(p.get(key)!=value for key,value in changes.items())
        if changed:
            if any(key in changes and p.get(key, default) != changes[key]
                   for key, default in (("description", ""), ("description_fields", []))):
                changes["description_updated_at"] = time.time()
            p.update(changes)
            S.put("project",p,project=pid)
            S.audit(u["id"],"update_project_settings",pid)
    value=P.status(p)
    return project_view(value,p,u) if u["role"]=="organization_api" else value

@app.get("/api/projects/{pid}/analysis-permission")
@app.put("/api/projects/{pid}/analysis-permission")
def analysis_permission(req:Request, pid:str, profile:str="default", body:dict=Body(default={})):
    from .analysis import scope
    write=req.method=="PUT"
    actor=user(req,admin=True,write=write)
    with S.LOCK:
        p=P.access(pid,actor,write)
        model=J.model_config(profile)
        key=scope(p,profile,model)
        if write:
            if type(body.get("enabled")) is not bool or body.get("scope") != key:
                raise S.Problem("模型或连接已变化，请重新确认授权",409)
            if p.get("sample_dataset") or not p.get("connection_revision"):
                raise S.Problem("请先配置真实数据连接")
            p["analysis_grant"]=key if body["enabled"] else None
            S.put("project",p,project=p["id"])
            S.audit(actor["id"],"enable_aggregate_analysis" if body["enabled"] else "disable_aggregate_analysis",p["id"])
        return {"scope":key,"enabled":p.get("analysis_grant")==key,"model":model["model"]}


@app.post("/api/projects/{pid}/reset")
def reset_project(req:Request,pid:str,body:dict=Body(...)):
    actor=user(req,write=True)
    return project_reset.reset(pid,actor,body)

@app.get("/api/projects/{pid}/connection")
def connection(req:Request,pid:str):
    u,p=project(req,pid);c=S.secret("conn:"+pid)
    return {"configured":bool(c),"fields":DS.sources.public(c)}

@app.get("/api/projects/{pid}/setup")
def setup_sources(req:Request,pid:str):
    actor,record=project(req,pid)
    A.require(record,actor,owner=True)
    return DS.capabilities()

@app.post("/api/projects/{pid}/setup/database/test")
def setup_database_test(req:Request,pid:str,body:dict=Body(...)):
    project(req,pid,True)
    start=time.monotonic()
    result=DS.check_database(pid,body)
    if FV.enabled(S.get("project",pid)):
        result["discovery_ms"]=round((time.monotonic()-start)*1000)
    return result

@app.post("/api/projects/{pid}/setup/database")
def setup_database(req:Request,pid:str,body:dict=Body(...)):
    actor,_=project(req,pid,True)
    return DS.finish_database(pid,body,actor["id"])

@app.put("/api/projects/{pid}/setup/csv/{token}")
async def setup_csv_upload(req:Request,pid:str,token:str,revision:str,reset_id:str|None=None):
    project(req,pid,True)
    return await DS.upload_csv(pid,token,req,revision,reset_id)

@app.delete("/api/projects/{pid}/setup/csv/{token}")
def setup_csv_delete(req:Request,pid:str,token:str,body:dict=Body(...)):
    project(req,pid,True)
    return DS.delete_csv(pid,token,body)

@app.post("/api/projects/{pid}/setup/csv")
def setup_csv_finish(req:Request,pid:str,body:dict=Body(...)):
    actor,_=project(req,pid,True)
    return DS.finish_csv(pid,body,actor["id"])

@app.post("/api/projects/{pid}/setup/sample")
def setup_sample(req:Request,pid:str,body:dict=Body(...)):
    actor,_=project(req,pid,True)
    return DS.finish_sample(pid,body,actor["id"])

@app.put("/api/projects/{pid}/connection")
def save_connection(req:Request,pid:str,body:dict=Body(...)):
    _,p=project(req,pid,True)
    if FV.enabled(p) and p.get("connection_revision") and p["data_source"]!="duckdb":
        candidate=P.database_parameters(p["data_source"],body,S.secret("conn:"+pid))
        stage="连接测试"
        try:
            if not R.connection_test(p["data_source"],candidate).get("ok"):
                raise ValueError()
            if p.get("active_release_id"):
                stage="已发布模型校验"
                R.probe_published_models(P.path_for(pid,p["active_release_id"]),p["data_source"],candidate)
        except Exception as exc:
            raise S.Problem(stage+"失败，原连接与发布版本未变。请检查地址、权限及表结构。",409,"candidate_failed") from exc
        with S.LOCK:
            _,current=project(req,pid,True)
            if not FV.enabled(current) or any(current.get(k)!=p.get(k) for k in ("connection_revision","active_release_id","data_source")):
                raise S.Problem("项目已更新，请重新验证候选连接。",409)
            return P.configure(pid,body)
    return P.configure(pid,body)
@app.post("/api/projects/{pid}/connection/test")
def test_connection(req:Request,pid:str):
    with S.LOCK:
        _,p=project(req,pid,True)
        revision=p.get("connection_revision")
        release=p.get("active_release_id")
        connection=S.secret("conn:"+pid)
    checked={"id":pid,"revision":revision,"release_id":release,"checked_at":time.time(),"state":"failed"}
    try:
        result=R.connection_test(p["data_source"],connection)
        if not result.get("ok"):raise S.Problem("连接探测未通过",400,"connection_failed")
        if release:
            result["published_models_checked"]=R.probe_published_models(P.path_for(pid,release),p["data_source"],connection)
    except S.Problem:raise
    except Exception as exc:
        raise S.Problem("连接失败，请核对地址、端口、凭据、SSL 与访问权限",400,"connection_failed") from exc
    else:
        checked["state"]="available"
        return result
    finally:
        with S.LOCK:
            current=S.get("project",pid)
            if current.get("connection_revision")==revision and current.get("active_release_id")==release:
                S.put("connection_check",checked,project=pid)
@app.get("/api/projects/{pid}/connection/tables")
def tables(req:Request,pid:str):
    u,p=project(req,pid)
    A.require(p,u,owner=True)
    try:return R.discover(p["data_source"],S.secret("conn:"+pid))
    except Exception:raise S.Problem("读取元数据失败，请检查连接",400,"discovery_failed")
@app.post("/api/projects/{pid}/connection/import")
def import_tables(req:Request,pid:str,body:dict=Body(...)):
    u,p=project(req,pid,True);available=R.discover(p["data_source"],S.secret("conn:"+pid))
    selected=body.get("tables",[])
    if not isinstance(selected,list) or any(not isinstance(item,str) for item in selected):
        raise S.Problem("所选表必须是名称数组")
    chosen=set(selected)
    tables=[t for t in available if ".".join(t[k] for k in ("catalog","schema","table")) in chosen]
    if len(tables)!=len(chosen):
        raise S.Problem("部分数据表已不可访问，请重新读取表结构",409)
    definitions=[P.source_table_definition(p["data_source"],table) for table in tables]
    if "columns" in body:
        columns, primary = body["columns"], body.get("primary_keys", [])
        if len(definitions)!=1 or not isinstance(columns,list) or not columns or not isinstance(primary,list):
            raise S.Problem("请选择一张表及需要建模的列")
        model=definitions[0]
        model["columns"]=[col for col in model["columns"] if col["name"] in columns]
        if len(model["columns"])!=len(columns) or any(key not in columns for key in primary):
            raise S.Problem("所选字段已变化，请重新读取表结构",409)
        model.pop("primary_key",None)
        if primary:
            model["primary_key"]=primary[0] if len(primary)==1 else primary
    return P.import_source_models(pid,definitions,available,body.get("base_revision"))

@app.post("/api/projects/{pid}/entities/{kind}/{key}/impacts")
def entity_impacts(req:Request,pid:str,kind:str,key:str,body:dict=Body(...)):
    project_module(req,pid,"modeling",True)
    return {"paths":P.definition_impacts(pid,kind,key,body.get("fields",[]))}

@app.post("/api/projects/{pid}/modeling/recommend-semantics")
def recommend_semantics(req:Request,pid:str,body:dict=Body(...)):
    project_module(req,pid,"modeling",True)
    return M.semantics(pid,body)

@app.put("/api/projects/{pid}/modeling/recommend-semantics")
def save_recommended_semantics(req:Request,pid:str,body:dict=Body(...)):
    project_module(req,pid,"modeling",True)
    return M.save_semantics(pid,body)

@app.post("/api/projects/{pid}/modeling/recommend-relationships")
def recommend_relationships(req:Request,pid:str,body:dict=Body(...)):
    project_module(req,pid,"modeling",True)
    return M.recommend_relationships(pid,body)

@app.put("/api/projects/{pid}/modeling/relationships")
def save_modeled_relationships(req:Request,pid:str,body:dict=Body(...)):
    with S.LOCK:
        _,_,access=project_module(req,pid,"modeling",True)
        return M.save_relationships(pid,body,owner=access["role"]=="owner")

@app.put("/api/projects/{pid}/entities/{kind}/{key}")
def entity(req:Request,pid:str,kind:str,key:str,body:dict=Body(...)):
    value=body.get("definition")
    if "yaml" in body:
        try:value=__import__("yaml").safe_load(body["yaml"])
        except Exception:raise S.Problem("YAML 格式错误")
    with S.LOCK:
        _,record,access=project_module(req,pid,"modeling",True)
        if access["role"]=="contributor":
            if kind not in P.KINDS:raise S.Problem("未知对象类型")
            P.namecheck(key)
            folder=P.path_for(pid)/kind/key
            file=folder/"metadata.yml"
            if not file.is_file():raise S.Problem("协作者只能更新已有定义",403)
            if kind=="models" and isinstance(value,dict):
                current=P.load_yaml(file,{})
                if (folder/"ref_sql.sql").is_file():current["ref_sql"]=(folder/"ref_sql.sql").read_text()
                if any(current.get(name)!=value.get(name) for name in ("table_reference","ref_sql")):
                    raise S.Problem("更换模型来源需要所有者权限",403)
        return P.edit_entity(pid,kind,key,value,body.get("base_revision"))
@app.delete("/api/projects/{pid}/entities/{kind}/{key}")
def remove_entity(req:Request,pid:str,kind:str,key:str,body:dict=Body(...)):
    project(req,pid,True);return P.delete_entity(pid,kind,key,body.get("base_revision"))
@app.put("/api/projects/{pid}/relationships")
def relationships(req:Request,pid:str,body:dict=Body(...)):
    with S.LOCK:
        _,_,access=project_module(req,pid,"modeling",True)
        rows=body.get("relationships")
        if access["role"]=="contributor":
            current=P.load_yaml(P.path_for(pid)/"relationships.yml",{}).get("relationships",[])
            if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
                raise S.Problem("关系必须为数组")
            if {P.namecheck(row.get("name")) for row in rows}!={row.get("name") for row in current}:
                raise S.Problem("协作者只能更新已有关系",403)
        return P.relationships(pid,rows,body.get("base_revision"))
@app.post("/api/projects/{pid}/knowledge/folders")
def create_knowledge_folder(req:Request,pid:str,body:dict=Body(...)):
    with S.LOCK:
        project_module(req,pid,"knowledge",True)
        return P.create_knowledge_folder(pid,body.get("path"),body.get("base_revision"))

@app.post("/api/projects/{pid}/knowledge/suggest")
def suggest_knowledge(req:Request,pid:str,body:dict=Body(...)):
    project_module(req,pid,"knowledge",True)
    prompt=settings_data.bounded_text(body.get("prompt"),3000,"需求",required=True)
    result=J.call_model(J.model_config(),[
        {"role":"system","content":"Draft one project knowledge Markdown file. Return only a JSON object with string fields path and content. Use .md, preferably in metrics/, glossary/, sql/ or rules/ when appropriate. Never claim to have checked a data source. Output Markdown only as the content value."},
        {"role":"user","content":prompt},
    ])
    if not isinstance(result,dict) or not isinstance(result.get("content"),str) or not result["content"].strip() or len(result["content"].encode())>256*1024:
        raise S.Problem("模型未返回有效的知识草稿",502,"model_contract")
    path=P.knowledge_relative(result.get("path"),file=True).as_posix()
    return {"path":path,"content":result["content"]}


@app.put("/api/projects/{pid}/knowledge")
def knowledge(req:Request,pid:str,body:dict=Body(...)):
    with S.LOCK:
        project_module(req,pid,"knowledge",True)
        return P.knowledge(pid,body.get("path",""),str(body.get("content","")),body.get("base_revision"),
                           bool(body.get("delete")),body.get("disabled"),body.get("create") is True)

@app.put("/api/projects/{pid}/lifecycle/retrieval")
def save_retrieval(req:Request,pid:str,body:dict=Body(...)):
    project(req,pid,True)
    return P.save_retrieval(pid,body.get("base_revision"),body.get("settings"))

@app.put("/api/projects/{pid}/lifecycle/regression")
def save_regression(req:Request,pid:str,body:dict=Body(...)):
    project(req,pid,True)
    return P.save_regression_suite(pid,body.get("base_revision"),body.get("yaml"))

@app.post("/api/projects/{pid}/lifecycle/validate")
def validate(req:Request,pid:str):
    project(req,pid,True);return P.validate(pid)
@app.post("/api/projects/{pid}/lifecycle/publish")
def publish(req:Request,pid:str,body:dict=Body(...)):
    u,p=project(req,pid,True);return P.publish(pid,body.get("base_revision"),u["id"],body.get("idempotency_key"))
@app.get("/api/projects/{pid}/lifecycle/releases")
def releases(req:Request,pid:str):
    _,record=project(req,pid,api_key=True)
    return sorted(S.objects("release",project=record["id"]),key=lambda x:x["created_at"],reverse=True)
@app.get("/api/projects/{pid}/explore")
def explore_home(req:Request,pid:str,release:str,topic:str=""):
    from .exploration import explore
    _,p,_=project_module(req,pid,"modeling")
    if not release or release!=p.get("active_release_id"):
        raise S.Problem("数据版本已更新，请刷新首页。",409,"context_changed")
    root=P.path_for(p["id"],release)
    info=explore(str(root),p.get("connection_revision"),release,p["data_source"],topic)
    actor,current,caps=project_module(req,pid,"modeling")
    if (release,current.get("connection_revision"))!=(current.get("active_release_id"),p.get("connection_revision")):
        raise S.Problem("数据版本已更新，请刷新首页。",409,"context_changed")
    if FV.enabled(current):
        from . import review
        if review.enabled(current) and caps["role"] in ("owner","contributor"):
            return {**info,"fixed_analysis":True,"review_lab":True}
        return {**info, "fixed_analysis": True}
    return info


@app.post("/api/projects/{pid}/review/{action}")
def review_action(req:Request,pid:str,action:str,body:dict=Body(...)):
    from . import review
    actor=project_api_actor(req,write=True)
    p=P.access(AK.resolve_id(actor,"project",pid),actor)
    req.state.api_history_project=p["id"]
    return review.dispatch(p,actor,action,body)


@app.post("/api/projects/{pid}/first/{action}")
def first_analysis(req:Request,pid:str,action:str,body:dict=Body(...)):
    with S.LOCK:
        actor,p,caps=project_module(req,pid,"modeling",write=True)
        if not FV.enabled(p) or action not in ("preview","run"):
            raise S.Problem("此项目未开启固定分析。",404)
        if not p.get("active_release_id") or body.get("release")!=p["active_release_id"]:
            raise S.Problem("发布版本已更新，请刷新。",409)
        if set(body)-{"options","release","ticket"}:
            raise S.Problem("只接受已审核的分析条件。")
        root=P.path_for(p["id"],p["active_release_id"])
        plan=FV.make_plan(p,root,body.get("options"))
        if action=="preview":
            return {"plan":plan,"ticket":FV.approval(actor,p,caps,plan)}
        key=FV.approval(actor,p,caps,plan,body.get("ticket") or {})
        run=J.create_run(p,actor,dict(mode="query",question=plan["question"],sql=plan["sql"],
                expected_release_id=p["active_release_id"],idempotency_key=key),
                approved_display={"fixed":plan})
        return visible_project_run(run,actor)


@app.get("/api/projects/{pid}/lifecycle/releases/{release_id}/completions")
def published_completions(req:Request,pid:str,release_id:str):
    _,record,_=project_module(req,pid,"modeling",api_key=True)
    pid=record["id"]
    root=P.path_for(pid,release_id)
    S.get("release",pid+":"+release_id)
    manifest=json.loads((root/"target/mdl.json").read_text())
    items=[]
    for model in [*manifest.get("models",[]),*manifest.get("views",[])]:
        items.append({"caption":model["name"],"value":model["name"],"meta":"模型或视图","score":1000})
        for column in model.get("columns",[]):
            if column.get("isHidden"):continue
            items.append({"caption":model["name"]+"."+column["name"],"value":column["name"],"meta":model["name"],"score":900})
    return items[:2000]

@app.get("/api/projects/{pid}/lifecycle/releases/{release_id}/definition")
def published_definition(req:Request,pid:str,release_id:str,path:str):
    _,record,_=project_module(req,pid,"knowledge" if path.startswith("knowledge/") else "modeling",api_key=True)
    return P.published_source(record["id"],release_id,path)

@app.post("/api/projects/{pid}/lifecycle/rollback")
def rollback(req:Request,pid:str,body:dict=Body(...)):
    u,p=project(req,pid,True);return P.rollback(pid,body.get("release_id",""),u["id"])

@app.post("/api/run-status")
def run_status(req:Request,body:dict=Body(...)):
    # Read only. A lost response must never cause another query or model call.
    with S.LOCK:
        actor=project_api_actor(req,write=True)
        p=P.access(AK.resolve_id(actor,"project",body.get("project_id")),actor)
        record=J.lookup_request(p,actor,body.get("idempotency_key"))
        if not record or record.get("deleted"):
            raise S.Problem("当前账号未找到该请求，请核对历史记录。",404)
        return visible_project_run(record,actor)


@app.post("/api/runs")
def run(req:Request,body:dict=Body(...)):
    with S.LOCK:
        u=project_api_actor(req,write=True)
        p=P.access(AK.resolve_id(u,"project",body.get("project_id")),u)
        req.state.api_history_project=p["id"]
        if getattr(req.state,"api_key_actor",None):
            mode=body.get("mode","ask")
            request_text=body.get("sql") or body.get("question","")
            thread=body.get("conversation_id","")
            req.state.api_history_input={"mode":mode if isinstance(mode,str) and len(mode)<=24 else None,
                                         "question": request_text[:5000] if isinstance(request_text,str) else "",
                                         "thread_id":thread[:100] if isinstance(thread,str) else ""}
        key=body.get("idempotency_key")
        if isinstance(key,str) and key.startswith(("approve:","first:")):
            raise S.Problem("无效的查询请求标识")
        api_key=getattr(req.state,"api_key_actor",None)
        # Chromium omits Fetch Metadata on plain HTTP LAN pages. The normal
        # session + CSRF checks still apply. API key requests cannot opt in.
        ui=api_key is None and (_web_request(req) or body.get("home_analysis") is True)
        result=J.create_run(p,u,body,activity_source="web" if ui else "api")
        if api_key:
            req.state.api_history_input.update(run_id=result["id"],thread_id=result["conversation_id"])
        return visible_project_run(result,u)
@app.post("/api/v2/run_sql")
def run_sql_v2(req:Request,body:dict=Body(...)):
    """Bounded synchronous view over the existing authorized read-only run service."""
    if not req.headers.get("authorization"):
        raise S.Problem("请使用项目 API 密钥",401,"unauthorized")
    sql=body.get("sql")
    pid=body.get("projectId")
    if (set(body)!={"projectId","sql"} or type(pid) not in (int,str)
            or not str(pid).isdigit() or len(str(pid))!=5
            or not isinstance(sql,str) or not sql.strip() or len(sql)>50000):
        raise S.Problem("请提供五位 projectId 和一条只读 sql",400,"invalid_input")
    task=run(req,{"project_id":str(pid),"mode":"query","sql":sql})
    req.state.api_history_input["mode"]="run_sql"
    deadline=time.monotonic()+12
    while task["status"] not in J.FINAL:
        if time.monotonic()>=deadline:
            return JSONResponse({"id":task["id"],"status":task["status"],"threadId":task["conversation_id"]},
                status_code=202,headers={"Location":"/api/runs/"+task["id"],"Cache-Control":"no-store"})
        time.sleep(.15)
        task=get_run(req,task["id"])
    if task["status"]!="completed":
        raise S.Problem("只读查询未完成，请查看 API 历史记录",422,"query_failed")
    data=task["result"]
    names=[col["name"] for col in data["columns"]]
    if len(set(names))!=len(names):
        raise S.Problem("结果列名重复，请指定唯一别名",422,"ambiguous_columns")
    records=[dict(zip(names,row,strict=True)) for row in data["rows"]]
    return JSONResponse({"id":task["id"],"threadId":task["conversation_id"],
        "records":records,"columns":data["columns"],"totalRows":data.get("row_count",len(records)),
        "truncated":bool(data.get("truncated"))},headers={"Cache-Control":"no-store"})


def open_home_plan(req,rid):
    u,r=owned(req,"run",rid,True)
    p=P.access(r["project_id"],u)
    plan=r.get("result",{})
    if r["status"]!="completed" or not plan.get("review_required") or not (plan.get("sql") or plan.get("panels")):
        raise S.Problem("此任务没有可确认的计划",409)
    if plan.get("expires_at",0)<=time.time() or r["connection_revision"]!=p.get("connection_revision") or r["release_id"]!=p.get("active_release_id"):
        raise S.Problem("计划已过期或连接、发布版本已变更，请重新生成",409)
    return u,r,p,plan

@app.post("/api/runs/{rid}/approve")
def approve_run(req:Request,rid:str,body:dict=Body(default={})):
    with S.LOCK:
        u,r,p,plan=open_home_plan(req,rid)
        if r.get("first_stage") and (not J.pilot_valid(r) or r.get("model_revision")!=J.model_config(r.get("model_profile","default")).get("revision")):
            raise S.Problem("权限、模型或项目版本已变更，请重新生成计划。",409)
        if FV.enabled(p) and (set(body)-{"panel_ids","date_filter"} or r.get("timezone")!=p.get("timezone","UTC")):
            raise S.Problem("审批不能更改查询条件，请重新生成计划。",409)
        if r.get("plan_decision")=="approved":
            return visible_project_run(S.get("run",r["plan_followup_id"]),u)
        if r.get("plan_decision"):
            raise S.Problem("该计划已关闭，请审核新计划",409)
        body={"mode":"query","sql":plan.get("sql",""),"question":r["question"],
              "expected_release_id":r["release_id"],"conversation_id":r["conversation_id"],"idempotency_key":"approve:"+rid}
        bundle={k:plan[k] for k in ("app_title","answer","panels","filterable")} if plan.get("panels") else None
        if bundle and "panel_ids" in body:
            picked=body["panel_ids"]
            known={item["id"] for item in bundle["panels"]}
            if not isinstance(picked,list) or not picked or any(not isinstance(id,str) or id not in known for id in picked):
                raise S.Problem("至少选择一个已审核的应用组件")
            bundle["panels"]=[item for item in bundle["panels"] if item["id"] in picked]
            bundle["filterable"]=J.home.can_filter(bundle["panels"]) and body.get("date_filter") is not False
        display=None if bundle else {k:plan[k] for k in ("answer","planned_chart","followups") if k in plan}
        if display is not None and r.get("home_mode") in ("agent","interactive"):
            display.update(analysis_mode=r["home_mode"], profile=r.get("model_profile","default"),
                           revision=r.get("model_revision"))
        run=J.create_run(p,u,body,bundle=bundle,approved_display=display,activity_source=r.get("activity_source","api"))
        r.update(plan_decision="approved",plan_followup_id=run["id"])
        S.put("run",r,u["id"],p["id"])
        return visible_project_run(run,u)

@app.post("/api/runs/{rid}/plan-decision")
def decide_home_plan(req:Request,rid:str,body:dict=Body(...)):
    with S.LOCK:
        u,r,p,_=open_home_plan(req,rid)
        if r.get("plan_decision"):
            raise S.Problem("该计划已处理",409)
        decision=body.get("decision")
        if decision not in ("cancelled","revise"):
            raise S.Problem("无效的计划操作")
        next_run=None
        if decision=="revise":
            detail=body.get("detail")
            if not isinstance(detail,str) or not detail.strip() or len(detail)>1500:
                raise S.Problem("请填写不超过 1500 字的计划修改要求")
            next_run=J.create_run(p,u,{"mode":"ask","home_mode":"agent","review":True,
                "question":r["question"][:3400]+"\\n修改计划要求："+detail.strip(),
                "conversation_id":r["conversation_id"],"expected_release_id":r["release_id"],
                "scope":r.get("scope"),"attachment":r.get("attachment"),"attachments":r.get("attachments"),"model_profile":r.get("model_profile","default"),"embedding_profile":r.get("embedding_profile"),
                "effort":r.get("effort"),"skill":r.get("skill")})
        r.update(plan_decision=decision,plan_followup_id=next_run["id"] if next_run else None)
        S.put("run",r,u["id"],p["id"])
        return {"plan":visible_project_run(r,u),"next":visible_project_run(next_run,u) if next_run else None}

def home_bundle(result):
    return {"app_title":result.get("app_title","分析应用"),"answer":result.get("answer",""),
            **({"presentation":result["presentation"]} if result.get("presentation") else {}),
            "filterable":bool(result.get("filterable")),
            "panels":[{k:i[k] for k in ("id","title","sql","kind","planned_sql") if k in i} for i in result["panels"]]}

@app.post("/api/runs/{rid}/app-filter")
def filter_home_app(req:Request,rid:str,body:dict=Body(...)):
    with S.LOCK:
        u,r=owned(req,"run",rid,True)
        p=P.access(r["project_id"],u)
        result=r.get("result",{})
        if r["status"]!="completed" or result.get("review_required") or not result.get("panels") or not result.get("filterable"):
            raise S.Problem("此应用不支持日期筛选",409)
        if r["connection_revision"]!=p.get("connection_revision"):
            raise S.Problem("数据连接已变更，请重新生成",409)
        bundle=home_bundle(result)
        if not body.get("reset"):bundle["dates"]=J.home.bindings(body)
        run=J.create_run(p,u,{"mode":"query","question":r["question"],"conversation_id":r["conversation_id"],
            "expected_release_id":r["release_id"]},bundle=bundle)
        return visible_project_run(run,u)

@app.get("/api/home/artifacts")
def home_artifacts(req:Request,project_id:str):
    u,p=project(req,project_id)
    items=[item for item in S.objects("home_artifact",project=project_id) if item["owner_id"]==u["id"] or item.get("shared")]
    return [artifact_summary(item,u) for item in sorted(items,key=lambda item:(item.get("pinned",False),item["created_at"]),reverse=True)]

def artifact_summary(item,u):
    return {k:v for k,v in item.items() if k not in ("bundle", "owner_id")} | {"editable":item["owner_id"]==u["id"]}

@app.post("/api/runs/{rid}/artifact")
def save_home_artifact(req:Request,rid:str,body:dict=Body(...)):
    with S.LOCK:
        u,r=owned(req,"run",rid,True)
        result=r.get("result",{})
        if not result.get("panels") or result.get("review_required") or result.get("expires_at",0)<=time.time():
            raise S.Problem("只能保存已执行且有效的应用",409)
        shared=body.get("shared") is True
        if shared:
            P.access(r["project_id"],u,True)
        bundle=home_bundle(result)
        if "presentation" in body:
            bundle["presentation"]=J.home.presentation(body["presentation"],bundle["panels"])
        item={"id":secrets.token_hex(12),"project_id":r["project_id"],"owner_id":u["id"],"run_id":rid,
              "conversation_id":r["conversation_id"],"release_id":r["release_id"],"connection_revision":r["connection_revision"],
              "title":bundle.get("presentation",{}).get("title") or result["app_title"],"created_at":time.time(),"shared":shared,"pinned":False,"bundle":bundle}
        S.put("home_artifact",item,u["id"],r["project_id"])
        return artifact_summary(item,u)

@app.patch("/api/home/artifacts/{aid}")
def edit_home_artifact(req:Request,aid:str,body:dict=Body(...)):
    with S.LOCK:
        u,item=owned(req,"home_artifact",aid,True)
        if "title" in body:
            title=body["title"]
            if not isinstance(title,str) or not title.strip() or len(title)>120:raise S.Problem("产物名称无效")
            item["title"]=title.strip()
        if "pinned" in body:
            if type(body["pinned"]) is not bool:raise S.Problem("置顶状态无效")
            item["pinned"]=body["pinned"]
        S.put("home_artifact",item,u["id"],item["project_id"])
        return artifact_summary(item,u)

@app.delete("/api/home/artifacts/{aid}")
def delete_home_artifact(req:Request,aid:str):
    owned(req,"home_artifact",aid,True)
    S.delete("home_artifact",aid)
    return {"ok":True}

@app.post("/api/home/artifacts/{aid}/run")
def run_home_artifact(req:Request,aid:str):
    with S.LOCK:
        u=user(req,write=True)
        item=S.get("home_artifact",aid)
        p=P.access(item["project_id"],u)
        if item["owner_id"]!=u["id"] and not item.get("shared"):
            raise S.Problem("产物不可访问",404)
        if item["connection_revision"]!=p.get("connection_revision"):
            raise S.Problem("数据连接已变更，请从源讨论串重新生成",409)
        bundle={**item["bundle"],"app_title":item["title"]}
        if bundle.get("presentation"):bundle["presentation"]={**bundle["presentation"],"title":item["title"]}
        return visible_project_run(J.create_run(p,u,{"mode":"query","question":item["title"],
            "expected_release_id":item["release_id"]},bundle=bundle),u)
@app.get("/api/runs")
def runs(req:Request,project_id:str,conversation_id:str=""):
    S.sweep()
    u,p=project(req,project_id,api_key=True)
    return [visible_project_run(r,u) for r in S.objects("run",owner=u["id"],project=p["id"]) if not r.get("deleted") and (not conversation_id or r["conversation_id"]==conversation_id)]
@app.get("/api/runs/{rid}")
def get_run(req:Request,rid:str):
    u,r=owned(req,"run",rid,api_key=True)
    if r.get("result",{}).get("expires_at",time.time()+1)<time.time():r.pop("result",None);r["result_expired"]=True
    return visible_project_run(r,u)
@app.get("/api/runs/{rid}/result")
def run_result(req:Request,rid:str):
    run=get_run(req,rid)
    if run.get("result_expired"):raise S.Problem("查询结果已过期",410,"result_expired")
    if "result" not in run:raise S.Problem("当前任务暂无结果",404,"result_unavailable")
    return {**run["result"],"run_id":rid}

@app.post("/api/runs/{rid}/cancel")
def cancel(req:Request,rid:str):
    u,_=owned(req,"run",rid,True,api_key=True);return visible_project_run(J.cancel(rid),u)
@app.post("/api/runs/{rid}/clarify")
def clarify(req:Request,rid:str,body:dict=Body(...)):
    u,r=owned(req,"run",rid,True);return visible_project_run(J.resume(rid,body.get("answer",""),u,P.access(r["project_id"],u),skip=body.get("skip") is True),u)
@app.get("/api/runs/{rid}/events")
def events(req:Request,rid:str):
    actor,_=owned(req,"run",rid)
    try:last=int(req.headers.get("last-event-id","0"))
    except ValueError:last=0
    def stream():
        cursor=last;deadline=time.monotonic()+200
        while time.monotonic()<deadline:
            try:r=visible_project_run(S.get("run",rid),actor)
            except S.Problem:return
            if r.get("deleted"):return
            for e in r.get("events",[]):
                if e["event_id"]>cursor:
                    cursor=e["event_id"]
                    yield "id: "+str(cursor)+"\ndata: "+json.dumps(e,ensure_ascii=False)+"\n\n"
            if r["status"] in J.FINAL or r["status"]=="clarifying":return
            yield ": heartbeat\n\n";time.sleep(.5)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
@app.get("/api/runs/{rid}/export")
def export(req:Request,rid:str,panel:int | None=None):
    r=get_run(req,rid);data=r.get("result")
    if panel is not None:
        items=(data or {}).get("panels",[])
        if not 0<=panel<len(items):raise S.Problem("组件不存在或结果已过期",404)
        data=items[panel].get("result")
    if not data or "columns" not in data:raise S.Problem("结果不存在或已过期",404)
    if data.get("truncated"):
        raise S.Problem("结果已截断，不能作为完整结果导出。请缩小范围或先汇总。",409,"result_truncated")
    out=io.StringIO();w=csv.writer(out)
    def safe(v):
        s="" if v is None else str(v)
        return "'"+s if s.lstrip().startswith(("=","+","-","@","\t","\r")) else s
    # Keep CSV rectangular, using the same measures and units as the table.
    # Limited SQL is explicitly named; driver truncation was rejected above.
    filename="result-limited.csv" if data.get("limited_scope") else "result.csv"
    w.writerow([safe(c["name"]) for c in data["columns"]])
    for row in data["rows"]:w.writerow([safe(v) for v in row])
    return Response("\ufeff"+out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename="+filename})
@app.get("/api/runs/{rid}/report")
def home_report(req:Request,rid:str):
    r=get_run(req,rid)
    data=r.get("result",{})
    if data.get("review_required") or not (data.get("columns") or data.get("panels")):
        raise S.Problem("当前查询没有可以生成报告的结果",404)
    lines=[data.get("app_title") or r.get("question") or "查询报告",
           "发布版本："+r["release_id"],str(data.get("answer") or "")]
    for item in data.get("panels") or [{"title":"数据","result":data}]:
        result=item["result"]
        lines.extend(["","## "+item["title"],"返回行数："+str(result["row_count"])])
        for row in result["rows"][:30]:
            lines.append(" · ".join(str(v) if v is not None else "—" for v in row))
        if result["truncated"] or result["row_count"]>30:
            lines.append("报告仅列前 30 行；请查看数据预览或导出 CSV。")
    return Response("\\n".join(lines),media_type="text/plain",headers={"Content-Disposition":"attachment; filename=report.txt"})

@app.post("/api/runs/{rid}/rating")
def rate_home_answer(req:Request,rid:str,body:dict=Body(...)):
    with S.LOCK:
        u,r=owned(req,"run",rid,True)
        if r["status"]!="completed" or type(body.get("helpful")) is not bool:
            raise S.Problem("请选择此答案是否有帮助")
        item={"id":rid,"owner_id":u["id"],"project_id":r["project_id"],"helpful":body["helpful"],"created_at":time.time()}
        S.put("home_rating",item,u["id"],r["project_id"])
        return {"helpful":item["helpful"]}

@app.post("/api/runs/{rid}/confirm")
def confirm(req:Request,rid:str,body:dict=Body(...)):
    u,r=owned(req,"run",rid,True);p=P.access(r["project_id"],u)
    if r["status"]!="completed" or not r.get("result",{}).get("columns") or not r["result"].get("sql"):raise S.Problem("只有成功执行的查询可以确认")
    if body.get("confirmed") is not True:raise S.Problem("请明确确认业务口径正确")
    name=P.namecheck(body.get("name","example_"+rid[:8]))
    from wren.memory.markdown import write_query_markdown
    # Write a native knowledge source in the draft, then publish through normal lifecycle.
    with S.LOCK:
        project_module(req,p["id"],"knowledge",True)
        P.check_revision(p["id"],body.get("base_revision"))
        folder=P.path_for(p["id"])/"knowledge/sql"
        from wren.memory.markdown import render_query_markdown
        text=render_query_markdown(r.get("question") or body.get("question","SQL 示例"),r["result"]["sql"],datasource=p["data_source"],source="user",tags=["confirmed","release:"+r["release_id"],"confirmed_by:"+u["id"]])
        S.atomic(folder/(name+".md"),text)
    P.mark_ui(p["id"])
    return P.browse(p["id"])

@app.get("/api/projects/{pid}/discussion-traces")
def discussion_traces(req:Request,pid:str):
    u,_=project(req,pid)
    owner=u["id"]
    discussions=S.objects("conversation",owner=owner,project=pid)
    ratings={item["id"]:item for item in S.objects("home_rating",owner=owner,project=pid)}
    comments={}
    for item in S.objects("feedback",owner=owner,project=pid):
        comments.setdefault(item["run_id"],[]).append(item["expected"])
    by_discussion={}
    for run in S.objects("run",owner=owner,project=pid):
        if not run.get("deleted"):
            by_discussion.setdefault(run["conversation_id"],[]).append(run)
    traces=[]
    for discussion in discussions:
        runs=by_discussion.get(discussion["id"],[])
        votes=[ratings[run["id"]]["helpful"] for run in runs if run["id"] in ratings]
        texts=[text[:500] for run in runs for text in comments.get(run["id"],[])]
        failures=sorted({run["error"]["code"] for run in runs if (run.get("error") or {}).get("code")})
        traces.append({
            "id":discussion["id"],"title":discussion["title"],"created_at":discussion["created_at"],
            "mode":discussion.get("home_mode") or ("query" if any(run["mode"]=="query" for run in runs) else "ask"),
            "positive":votes.count(True),"negative":votes.count(False),"feedback":texts[-5:],
            "failures":failures,"feedback_by":u["name"] if votes or texts else "",
        })
    return sorted(traces,key=lambda item:item["created_at"],reverse=True)

def tracing_kind(run):
    result = run.get("result") or {}
    return run.get("trace_kind") or J.trace_kind(run, result)


@app.get("/api/projects/{pid}/thread-tracing")
def thread_tracing(req:Request, pid:str):
    actor, record = project(req, pid)
    A.require(record, actor, owner=True)
    uid = actor["id"]
    org = A.organization_id(record)
    members = [{"id": account["id"], "name": account["name"], "email": account["email"]}
               for account in A.org_accounts(org) if A.role(record, account)]
    groups = A.organization_groups(org)
    threads = {item["id"] for item in S.objects("conversation", owner=uid, project=pid)}
    ratings = {item["id"]: item for item in S.objects("home_rating", owner=uid, project=pid)}
    comments = {}
    for item in S.objects("feedback", owner=uid, project=pid):
        current = comments.get(item["run_id"])
        if not current or (item["created_at"], item["id"]) > (current["created_at"], current["id"]):
            comments[item["run_id"]] = item
    traces = []
    for run in S.objects("run", owner=uid, project=pid):
        if run.get("deleted") or run.get("conversation_id") not in threads:
            continue
        rid = run["id"]
        rating, comment = ratings.get(rid), comments.get(rid)
        feedback = comment or rating
        traces.append({
            "id": rid, "thread_id": run["conversation_id"], "created_at": run["created_at"],
            "type": tracing_kind(run), "feedback_id": feedback["id"] if feedback else None,
            "feedback_by": uid if feedback else None,
            "rating": ("positive" if rating["helpful"] else "negative") if rating else ("comment" if comment else None),
            "failure_reason": (run.get("error") or {}).get("code"),
        })
    traces.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    return {"traces": traces, "members": members, "groups": groups}


@app.get("/api/projects/{pid}/thread-tracing/{rid}")
def thread_trace_detail(req:Request, pid:str, rid:str):
    actor, record = project(req, pid)
    A.require(record, actor, owner=True)
    _, run = owned(req, "run", rid)
    if run["project_id"] != pid:
        raise S.Problem("追踪记录不可访问", 404)
    _, thread = owned(req, "conversation", run["conversation_id"])
    kind = tracing_kind(run)
    safe = J.visible_run(run)
    result = safe.get("result") or {}
    sql = result.get("sql") or run.get("sql")
    if not sql:
        sql = "\n\n".join(panel["sql"] for panel in result.get("panels", []) if panel.get("sql"))
    profile = next(iter(S.objects("user_profile", owner=actor["id"])), {})
    display_name = " ".join(filter(None, (profile.get("first_name"), profile.get("last_name"))))
    return {
        "id": rid, "thread_id": thread["id"], "thread_title": thread["title"],
        "question": run.get("question") or thread["title"], "created_at": run["created_at"],
        "creator": display_name or actor["name"], "creator_email": settings_data.email_for_account(actor),
        "type": kind, "status": "review" if result.get("review_required") else run["status"],
        "sql": sql, "answer": result.get("answer") or result.get("overview"),
        "error": (run.get("error") or {}).get("message"), "result_expired": safe.get("result_expired", False),
    }


@app.get("/api/conversations")
def conversations(req:Request,project_id:str):
    u,p=project(req,project_id);return sorted(S.objects("conversation",owner=u["id"],project=project_id),key=lambda x:x["created_at"],reverse=True)
@app.patch("/api/conversations/{cid}")
def rename_conversation(req:Request,cid:str,body:dict=Body(...)):
    with S.LOCK:
        u,c=owned(req,"conversation",cid,True)
        if "title" in body:
            title=body["title"]
            if not isinstance(title,str) or not title.strip() or len(title)>100:raise S.Problem("讨论串名称无效")
            c["title"]=title.strip()
        if "folder_id" in body:
            folder=body["folder_id"]
            if folder is not None:
                _,item=owned(req,"home_folder",folder,True)
                if item["project_id"]!=c["project_id"]:raise S.Problem("文件夹与讨论串不属于同一个项目")
            c["folder_id"]=folder
        S.put("conversation",c,u["id"],c["project_id"])
        return c

@app.get("/api/home/folders")
def home_folders(req:Request,project_id:str):
    u,p=project(req,project_id)
    return S.objects("home_folder",owner=u["id"],project=project_id)

@app.post("/api/home/folders")
def create_home_folder(req:Request,body:dict=Body(...)):
    u,p=project(req,body.get("project_id"))
    user(req,write=True)
    name=body.get("name")
    if not isinstance(name,str) or not name.strip() or len(name)>100:raise S.Problem("文件夹名称无效")
    with S.LOCK:
        current=S.objects("home_folder",owner=u["id"],project=p["id"])
        if len(current)>=100 or any(i["name"]==name.strip() for i in current):
            raise S.Problem("文件夹重名或已达数量上限",409)
        folder={"id":secrets.token_hex(12),"owner_id":u["id"],"project_id":p["id"],"name":name.strip()}
        S.put("home_folder",folder,u["id"],p["id"])
        return folder
@app.delete("/api/conversations/{cid}")
def delete_conversation(req:Request,cid:str):
    with S.LOCK:
        u,c=owned(req,"conversation",cid,True)
        for r in S.objects("run",owner=u["id"],project=c["project_id"]):
            if r["conversation_id"]==cid:
                for feedback in S.objects("feedback",owner=u["id"],project=c["project_id"]):
                    if feedback["run_id"]==r["id"]:S.delete("feedback",feedback["id"])
                S.delete("home_rating",r["id"])
                J.cancel(r["id"]);r=S.get("run",r["id"]);r["deleted"]=True;S.put("run",r,u["id"],r["project_id"])
        S.delete("conversation",cid);return {"ok":True}
@app.get("/api/dashboards")
def dashboards(req:Request,project_id:str):
    u,p=project(req,project_id);return S.objects("dashboard",owner=u["id"],project=project_id)
@app.post("/api/dashboards")
def dashboard(req:Request,body:dict=Body(...)):
    with S.LOCK:
        u,p=project(req,body.get("project_id"));user(req,write=True)
        d={"id":secrets.token_hex(12),"owner_id":u["id"],"project_id":p["id"],"name":str(body.get("name","分析看板"))[:100],"cards":[],"layout":[]}
        S.put("dashboard",d,u["id"],p["id"]);return d
@app.put("/api/dashboards/{did}")
def save_dashboard(req:Request,did:str,body:dict=Body(...)):
    with S.LOCK:
        u,d=owned(req,"dashboard",did,True)
        for card in body.get("cards",[]):
            if not isinstance(card,dict) or not isinstance(card.get("sql"),str):raise S.Problem("卡片必须包含 SQL")
        if not isinstance(body.get("cards",d["cards"]),list) or len(body.get("cards",d["cards"]))>30:raise S.Problem("看板最多保存 30 个卡片")
        if not isinstance(body.get("layout",d["layout"]),list):raise S.Problem("布局必须是数组")
        d.update({k:body[k] for k in ["name","cards","layout"] if k in body});S.put("dashboard",d,u["id"],d["project_id"]);return d
@app.delete("/api/dashboards/{did}")
def delete_dashboard(req:Request,did:str):
    owned(req,"dashboard",did,True);S.delete("dashboard",did);return {"ok":True}

@app.get("/api/settings/budgets")
def execution_budgets(req:Request):
    user(req,True)
    return J.budgets.current()

@app.put("/api/settings/budgets")
def update_execution_budgets(req:Request,body:dict=Body(...)):
    user(req,True,True)
    return J.budgets.save(body)

@app.get("/api/settings/agent/memories")
def read_agent_memory(req:Request,project_id:str):
    from . import agent_memory
    actor, record = project(req, project_id)
    content = agent_memory.read(actor["id"], record["id"])["content"]
    return JSONResponse({"content":content}, headers={"Cache-Control":"no-store"})

@app.delete("/api/settings/agent/memories")
def reset_agent_memory(req:Request,project_id:str):
    from . import agent_memory
    with S.LOCK:
        actor = user(req, write=True)
        record = P.access(project_id, actor)
        agent_memory.reset(actor["id"], record["id"])
    return JSONResponse({"content":""}, headers={"Cache-Control":"no-store"})

@app.get("/api/home/skills")
def home_skills(req:Request,project_id:str|None=None):
    if project_id:project(req,project_id)
    else:user(req)
    builtin=[{"id":name,"label":J.home.SKILL_LABELS[name]}
             for name,enabled in J.home.builtin_skills(project_id).items() if enabled]
    custom={**J.home.custom_skills(),**J.home.custom_skills(project_id)}
    return builtin+[{"id":name,"label":item["label"]} for name,item in custom.items() if item["enabled"]]

@app.get("/api/settings/home-skills")
def home_skill_settings(req:Request,project_id:str|None=None):
    user(req,True)
    custom=J.home.custom_skills(project_id)
    if project_id:
        project(req,project_id)
        builtin=[{"id":name,"label":J.home.SKILL_LABELS[name],"enabled":enabled,"builtin":True}
                 for name,enabled in J.home.builtin_skills(project_id).items()]
        legacy=[{"id":name,**item,"legacy":True} for name,item in J.home.custom_skills().items()
                if name not in custom]
    else:
        builtin=[]
        legacy=[]
    return builtin+legacy+[{"id":name,**item} for name,item in custom.items()]

@app.post("/api/settings/home-skills/import")
async def import_home_skill(req:Request,project_id:str,package_format:bool=False):
    admin=user(req,True,True)
    project(req,project_id,True)
    from .skill_archives import read_skill_archive
    item, ignored = read_skill_archive(await req.body(), package_format=package_format)
    sid=item.pop("id")
    with S.LOCK:
        items=J.home.custom_skills(project_id)
        if sid in items or (package_format and (sid in J.home.custom_skills() or item["label"] in J.home.SKILLS)):
            raise S.Problem("同名技能已存在",409)
        if len(items)>=30:raise S.Problem("最多配置 30 个自定义技能")
        items[sid]=item
        S.secret("home_skills:"+project_id,items)
        S.audit(admin["id"],"home_skill_config_changed",project_id+":"+sid)
    return {"id":sid,"ignored_files":ignored,**item}

@app.patch("/api/settings/home-skills/{sid}")
def toggle_builtin_skill(req:Request,sid:str,project_id:str,body:dict=Body(...)):
    admin=user(req,True,True)
    project(req,project_id,True)
    enabled=body.get("enabled")
    if sid not in J.home.SKILLS or type(enabled) is not bool:
        raise S.Problem("无效的内置技能或状态")
    key="home_skills_disabled:"+project_id
    with S.LOCK:
        disabled=S.secret(key)
        if enabled:disabled.pop(sid,None)
        else:disabled[sid]=True
        S.secret(key,disabled)
        S.audit(admin["id"],"home_skill_config_changed",project_id+":"+sid)
    return {"enabled":enabled}

@app.put("/api/settings/home-skills/{sid}")
def save_home_skill(req:Request,sid:str,body:dict=Body(...),project_id:str|None=None):
    admin=user(req,True,True)
    if project_id:project(req,project_id,True)
    if not sid.startswith("custom_"):raise S.Problem("自定义技能标识须以 custom_ 开头")
    P.namecheck(sid)
    label,content,enabled=body.get("label"),body.get("content"),body.get("enabled",True)
    if not isinstance(label,str) or not 1<=len(label.strip())<=80 or not isinstance(content,str) or not 1<=len(content.strip())<=4000 or type(enabled) is not bool:
        raise S.Problem("技能需包含名称和不超过 4000 字的分析说明")
    with S.LOCK:
        items=J.home.custom_skills(project_id)
        if sid not in items and len(items)>=30:raise S.Problem("最多配置 30 个自定义技能")
        description=body.get("description",items.get(sid,{}).get("description",""))
        if not isinstance(description,str) or len(description)>500:raise S.Problem("技能描述最多 500 字")
        items[sid]={"label":label.strip(),"description":description.strip(),"content":content.strip(),"enabled":enabled}
        S.secret("home_skills:"+project_id if project_id else "home_skills",items)
        S.audit(admin["id"],"home_skill_config_changed",project_id+":"+sid if project_id else sid)
    return {"ok":True}


@app.get("/api/home/usage")
def home_usage(req:Request,project_id:str,days:int=7):
    u,p=project(req,project_id)
    if days not in (1,7,30):raise S.Problem("统计日期仅支持 1、7、30 天")
    start=time.time()-days*86400
    runs=[r for r in S.objects("run",owner=u["id"],project=project_id) if r.get("created_at",0)>=start and not r.get("deleted")]
    metrics={}
    for item in runs:
        usage=item.get("usage")
        if not usage:continue
        name=item.get("model_name") or "默认模型"
        row=metrics.setdefault(name,{"model":name,"runs":0,"input":0,"cached_input":0,"output":0})
        row["runs"]+=1
        for key in ("input","cached_input","output"):row[key]+=usage.get(key,0)
    return {"days":days,"models":list(metrics.values())}

@app.get("/api/home/embeddings")
def home_embeddings(req:Request):
    user(req)
    return [{"id":key,"label":item["label"]} for key,item in J.embeddings.profiles().items()]

@app.get("/api/settings/embeddings")
def embedding_settings(req:Request):
    user(req,True)
    return [{"id":key,"label":item["label"],"model":item["model"],"base_url":item["base_url"]}
            for key,item in J.embeddings.profiles().items()]

@app.put("/api/settings/embeddings/{profile}")
def save_embedding(req:Request,profile:str,body:dict=Body(...)):
    admin=user(req,True,True)
    P.namecheck(profile)
    with S.LOCK:
        profiles=J.embeddings.profiles()
        if profile not in profiles and len(profiles)>=12:
            raise S.Problem("最多可配置 12 个 Embedding 模型")
        config=J.embeddings.normalize(body,profiles.get(profile,{}))
        if any(k!=profile and v["label"]==config["label"] for k,v in profiles.items()):
            raise S.Problem("该显示名称已存在")
        profiles[profile]=dict(config,revision=secrets.token_hex(16))
        S.secret("embedding_models",profiles)
        S.audit(admin["id"],"embedding_config_changed",profile)
    return {"ok":True}

@app.post("/api/settings/embeddings/{profile}/test")
def test_embedding(req:Request,profile:str):
    user(req,True,True)
    vectors=J.embeddings.encode(J.embeddings.config(profile),["模型连接测试","知识检索测试"])
    return {"ok":True,"dimensions":len(vectors[0])}

@app.post("/api/settings/home-models/{profile}/test")
def test_alternative(req:Request,profile:str):
    user(req,True,True)
    result=J.call_model(J.model_config(profile),[{"role":"user","content":'Return a JSON object with key "sql" containing SELECT 1.'}])
    if not isinstance(result,dict) or str(result.get("sql","")).strip().rstrip(";").upper()!="SELECT 1":
        raise S.Problem("模型未遵循 JSON 协议",502,"model_contract")
    return {"ok":True}

@app.get("/api/home/models")
def home_models(req:Request):
    user(req)
    default=S.secret("model")
    choices=[{"id":"default","label":default["model"],"effort_enabled":J.home.supports_effort(default)}] if default.get("model") else []
    return choices+[{"id":id,"label":item["label"],"effort_enabled":J.home.supports_effort(item)} for id,item in J.home.profiles().items()]

@app.get("/api/settings/home-models")
def home_model_settings(req:Request):
    user(req,True)
    return [{"id":id,**{k:v for k,v in item.items() if k not in ("api_key","revision")}} for id,item in J.home.profiles().items()]

@app.put("/api/settings/home-models/{profile}")
def save_home_model(req:Request,profile:str,body:dict=Body(...)):
    admin=user(req,True,True)
    P.namecheck(profile)
    if profile=="default":raise S.Problem("请通过默认模型设置更新此模型")
    with S.LOCK:
        profiles=J.home.profiles()
        if profile not in profiles and len(profiles)>=12:raise S.Problem("最多可配置 12 个备用生成模型")
        profiles[profile]={**J.home.normalize_profile(body,profiles.get(profile,{})),"revision":secrets.token_hex(8)}
        S.secret("home_models",profiles)
        S.audit(admin["id"],"home_model_config_changed",profile)
    return {"ok":True}

@app.get("/api/settings/model")
def model_settings(req:Request):
    user(req,True)
    c=S.secret("model")
    return {"base_url":c.get("base_url"),"model":c.get("model"),"revision":c.get("revision"),
        "configured":J.provider_status(c)["state"]!="unconfigured","timeout_seconds":c.get("timeout_seconds",60),
        "status":J.provider_status(c)}

@app.put("/api/settings/model")
def save_model(req:Request,body:dict=Body(...)):
    admin=user(req,True,True)
    with S.LOCK:
        old=S.secret("model")
        new={**old,**{k:v for k,v in body.items() if k in ("base_url","model","api_key") and v}}
        if any(k in new and (not isinstance(new[k],str) or not new[k].strip()) for k in ("base_url","model","api_key")):
            raise S.Problem("模型设置字段无效")
        if new.get("base_url") and not new["base_url"].startswith(("http://","https://")):raise S.Problem("模型地址无效")
        timeout=body.get("timeout_seconds",old.get("timeout_seconds",60))
        if type(timeout) is not int or not 1<=timeout<=120:
            raise S.Problem("模型请求超时须为 1 至 120 秒的整数")
        new.update(revision=secrets.token_hex(8),timeout_seconds=timeout)
        new.pop("last_check",None)
        S.secret("model",new)
        S.audit(admin["id"],"model_config_changed","application")
    return {"configured":J.provider_status(new)["state"]!="unconfigured","status":J.provider_status(new)}

@app.post("/api/settings/model/test")
def test_model(req:Request):
    user(req,True,True)
    config=J.model_config()
    check={"revision":config.get("revision"),"state":"failed","checked_at":time.time()}
    try:
        r=J.call_model(config,[{"role":"user","content":'Return a JSON object with one key "sql" containing the SQL query SELECT 1.'}])
        if not isinstance(r,dict) or str(r.get("sql","")).strip().rstrip(";").upper()!="SELECT 1":
            raise S.Problem("模型未遵循 JSON 协议",502,"model_contract")
    except S.Problem as exc:
        check.update(state="failed",error_code=exc.code)
        raise
    else:
        check["state"]="available"
    finally:
        with S.LOCK:
            current=S.secret("model")
            if current.get("revision")==config.get("revision") and current:
                S.secret("model",{**current,"last_check":check})
    return {"ok":True,"status":J.provider_status({**config,"last_check":check})}

@app.get("/api/settings/diagnostics")
def diagnostics(req:Request):
    admin=user(req,True)
    # Export fixed fields only. Even historical error strings can contain business data.
    from importlib.metadata import version
    with S.db() as db:
        counts={kind:db.execute("SELECT count(*) FROM objects WHERE kind=?",(kind,)).fetchone()[0]
                for kind in ("project","conversation","run","dashboard")}
    report={"application":app.version,"generated_at":time.time(),
            "packages":{name:version(name) for name in ("wrenai","wren-core-py","duckdb","fastapi")},
            "counts":counts,"execution_budget":J.budgets.current()}
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("diagnostics.json",json.dumps(report,indent=2))
    S.audit(admin["id"],"export_diagnostics","application")
    return Response(output.getvalue(),media_type="application/zip",
                    headers={"Content-Disposition":"attachment; filename=wren-diagnostics.zip","Cache-Control":"no-store"})

@app.get("/api/organizations/{oid}/activity")
def organization_activity(req:Request,oid:str,source:str,start:float,end:float):
    from math import isfinite
    actor=user(req,True)
    if source not in ("web","api") or not (isfinite(start) and isfinite(end) and start<end):
        raise S.Problem("无效的活动筛选条件")
    return OA.list_activity(oid,actor,source,start,end)


@app.get("/api/organizations/{oid}/activity/{log_id}")
def organization_activity_detail(req:Request,oid:str,log_id:str):
    return OA.activity_detail(oid,log_id,user(req,True))


@app.get("/api/organizations/{oid}/audit")
def organization_audit(req:Request, oid:str):
    user(req, True)
    if not any(org["id"] == oid for org in P.organization_records()):
        raise S.Problem("组织不存在", 404)
    default = P.DEFAULT_ORGANIZATION["id"]
    projects = {
        item["id"]: item["name"] for item in S.objects("project")
        if item.get("organization_id", default) == oid
    }
    organization_actions = {"create_organization", "rename_organization"}
    project_actions = {"publish", "rollback", "import_project", "update_project_settings", "home_skill_config_changed", "update_project_access"}
    with S.db() as connection:
        names = dict(connection.execute("SELECT id,name FROM users"))
        events = []
        for row in connection.execute("SELECT * FROM audit ORDER BY id DESC"):
            event = dict(row)
            target, _, _ = event["target"].partition(":")
            action = event["action"]
            if action in organization_actions and target == oid:
                kind, name = "组织", ""
            elif action in project_actions and target in projects:
                kind, name = "项目", projects[target]
            else:
                continue
            events.append({**event, "kind": kind, "project_name": name,
                           "actor": names.get(event["user_id"], event["user_id"])})
            if len(events) == 100:
                break
    return events


@app.get("/api/settings/audit")
def audit(req:Request):
    user(req,True)
    with S.db() as c:return [dict(x) for x in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100")]


@app.put("/api/projects/{pid}/connection/duckdb")
async def upload_duckdb(req:Request,pid:str):
    data=await req.body()
    if len(data)>10*1024*1024:raise S.Problem("上传超过 10 MiB",413)
    with S.LOCK:
        _,p=project(req,pid,True)
        if p["data_source"]!="duckdb":raise S.Problem("此接口只适用于 DuckDB")
        if p.get("active_release_id"):raise S.Problem("已有发布版本的项目不能替换数据文件，请新建项目导入",409)
        target=S.DATA/"projects"/pid/"database";target.mkdir(parents=True,exist_ok=True)
        temp=target/".upload.tmp";temp.write_bytes(data);os.chmod(temp,0o600)
        try:
            import duckdb
            with duckdb.connect(str(temp),read_only=True) as c:c.execute("SELECT 1")
            temp.replace(target/"warehouse.duckdb")
        except Exception:raise S.Problem("文件不是可读取的 DuckDB 数据库")
        finally:temp.unlink(missing_ok=True)
        return P.configure(pid,{})

@app.get("/api/projects/{pid}/archive")
def export_project(req:Request,pid:str):
    project_module(req,pid,"modeling")
    project_module(req,pid,"knowledge")
    out=io.BytesIO();root=P.path_for(pid)
    P.digest(root)
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for f in root.rglob("*"):
            rel=f.relative_to(root)
            if f.is_file() and not any(x.startswith(".") or x=="target" for x in rel.parts):z.write(f,str(rel))
    return Response(out.getvalue(),media_type="application/zip",headers={"Content-Disposition":"attachment; filename=wren-project.zip"})

@app.put("/api/projects/{pid}/archive")
async def import_project(req:Request,pid:str):
    u,p=project(req,pid,True)
    base=req.headers.get('x-project-revision')
    data=await req.body()
    if len(data)>10*1024*1024:raise S.Problem('压缩包超过 10 MiB',413)
    temp=S.DATA/'imports'/secrets.token_hex(12);temp.mkdir(parents=True)
    try:
        try:z=zipfile.ZipFile(io.BytesIO(data))
        except Exception:raise S.Problem('无效 ZIP 文件')
        total=0
        with z:
            if len(z.infolist())>1000:raise S.Problem('文件数超过 1000')
            imported_paths=set()
            for info in z.infolist():
                rel=Path(info.filename)
                if rel.is_absolute() or '..' in rel.parts or any(x.startswith('.') for x in rel.parts) or (info.external_attr>>16)&0o170000==0o120000:raise S.Problem('压缩包包含不安全路径或软链接')
                if info.is_dir():continue
                if rel in imported_paths:raise S.Problem("压缩包包含重复文件")
                imported_paths.add(rel)
                if rel.parts[0] not in ['wren_project.yml','relationships.yml','regression.yml','retrieval.yml','models','views','cubes','knowledge','instructions.md']:raise S.Problem('不支持的项目文件：'+str(rel))
                if rel.suffix not in ['.yml','.yaml','.md','.sql'] and not (rel.parts[0]=='knowledge' and rel.name.endswith('.md.disabled')):raise S.Problem('不支持的文件类型')
                total+=info.file_size
                if info.file_size>1024*1024 or total>20*1024*1024:raise S.Problem('解压后的项目超过限制',413)
                dest=temp/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(info))
        cfg=P.load_yaml(temp/'wren_project.yml',{})
        if cfg.get('schema_version')!=5:raise S.Problem('请先用 Wren CLI 升级到 schema_version 5')
        if cfg.get('data_source')!=p['data_source']:raise S.Problem('导入项目的数据源类型不匹配')
        cfg['profile']=pid;P.save_yaml(temp/'wren_project.yml',cfg)
        for folder in ['models','views','cubes','knowledge/rules','knowledge/glossary','knowledge/metrics','knowledge/caveats','knowledge/sql']:(temp/folder).mkdir(parents=True,exist_ok=True)
        from wren.context import validate_project
        errors=[str(i) for i in validate_project(temp) if i.level=='error']
        if errors:raise S.Problem('; '.join(errors)[:1800])
        with S.LOCK:
            P.check_revision(pid,base)
            source=P.path_for(pid);old=source.with_name('source.before-import')
            if old.exists():shutil.rmtree(old)
            source.rename(old)
            try:temp.rename(source)
            except:old.rename(source);raise
            shutil.rmtree(old)
        S.audit(u['id'],'import_project',pid)
        P.mark_ui(pid)
        return P.browse(pid)
    finally:
        if temp.exists():shutil.rmtree(temp)

@app.get('/api/settings/retention')
def retention(req:Request):
    user(req,True);return S.retention()
@app.put('/api/settings/retention')
def save_retention(req:Request,body:dict=Body(...)):
    u=user(req,True,True)
    result_days=body.get('result_days');metadata_days=body.get('metadata_days')
    if not isinstance(result_days,int) or not isinstance(metadata_days,int) or not 1<=result_days<=metadata_days<=365:raise S.Problem('保留期限须为 1 至 365 天，元数据期限不能小于结果期限')
    cfg={'id':'retention','result_days':result_days,'metadata_days':metadata_days};S.put('settings',cfg);S.audit(u['id'],'retention_changed','settings');return cfg

@app.get('/api/source')
def corresponding_source():
    from fastapi.responses import FileResponse
    archive=S.ROOT/'artifacts/wren-context-ui-source.zip'
    if not archive.is_file():raise S.Problem('对应源码包尚未构建，请由管理员运行 scripts/package_source.py',503)
    return FileResponse(archive,filename='wren-context-ui-source.zip',media_type='application/zip')

@app.get("/api/legal")
def legal(req:Request):
    user(req)
    return {"license":(S.ROOT/"LICENSE").read_text(),"sources":(S.ROOT/"docs/THIRD-PARTY.md").read_text()}

@app.get("/api/legal/source")
def corresponding_source(req:Request):
    user(req)
    from fastapi.responses import FileResponse
    archive=S.ROOT/"artifacts/wren-context-ui-source.zip"
    if not archive.is_file():raise S.Problem("源码包尚未生成，请运行 scripts/package_source.py",503)
    return FileResponse(archive,media_type="application/zip",filename=archive.name)

@app.post("/api/runs/{rid}/feedback")
def save_feedback(req:Request,rid:str,body:dict=Body(...)):
    with S.LOCK:
        u,r=owned(req,"run",rid,True)
        if r.get("result_expired") or (r.get("result") or {}).get("expires_at",time.time()+1)<=time.time():
            raise S.Problem("原结果已过期，请重新分析后再提交反馈。",410,"result_expired")
        expected=body.get("expected")
        if not isinstance(expected,str) or not expected.strip() or len(expected)>5000:
            raise S.Problem("请填写预期口径，最多5000字符")
        record={"id":secrets.token_hex(12),"owner_id":u["id"],"project_id":r["project_id"],
                "run_id":rid,"question":r.get("question"),"release_id":r["release_id"],
                "sql":r.get("result",{}).get("sql"),"expected":expected,
                "result":r.get("result"),"created_at":time.time()}
        S.put("feedback",record,u["id"],r["project_id"])
        return {"id":record["id"],"saved":True}
