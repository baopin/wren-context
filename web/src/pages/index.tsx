import WorkspaceCreate from '../components/context/WorkspaceCreate';
import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Form,Input,Layout,Popover,Spin,message} from 'antd';
import {SettingOutlined} from '@ant-design/icons';
import {useRouter} from 'next/router';
import PageLayout from '@/components/layouts/PageLayout';
import {api,setCSRF} from '@/components/context/api';
import ModelingWorkspace from '@/components/context/ModelingWorkspace';
import type {ModelingRoute} from '@/components/context/ModelingRecommendations';
import Knowledge from '@/components/context/Knowledge';
import Query from '@/components/context/Query';
import Connection from '@/components/context/Connection';
import DataConnectionSetup from '@/components/context/DataConnectionSetup';
import Dashboards from '@/components/context/Dashboards';
import SettingsWorkspace from '@/components/context/SettingsWorkspace';
import type {OrganizationTab} from '@/components/context/OrganizationMembers';
import type {ActivityTab} from '@/components/context/OrganizationAudit';
import {accessTabs,type AccessTab} from '@/components/context/ProjectAccessSettings';
import SetupGuide from '@/components/context/SetupGuide';
import ApiManagement,{type ApiManagementTab} from '@/components/context/ApiManagement';
import {ProjectSecurity} from '@/components/context/ProjectAccess';
import WorkspaceNavigation,{NavigationProject,Organization} from '@/components/context/WorkspaceNavigation';

const primary=[['query','首页'],['models','建模'],['knowledge','知识'],['api','API']];
const secondary=[['connection','数据接入'],['dashboards','分析看板'],['settings','项目与设置'],['security','数据安全']];
const descriptions={
  knowledge:'让业务规则、术语和确认示例成为可追溯的上下文。',
  connection:'连接数据源，选择需要建模的表。',
  dashboards:'保存常用分析，并在需要时刷新结果。',
  settings:'管理项目发布、生成模型和执行预算。',
};
const demoProjectName='销售演示（合成数据）';

type Selection={organizationId?:string;projectId?:string};
const defaultOrganization='default';

function stored(key:string){
  try{return localStorage.getItem(key)||undefined}catch{return undefined}
}

function remember(key:string,value:string){
  try{localStorage.setItem(key,value)}catch{}
}

function chooseProject(projects:NavigationProject[],organizationId:string,userId:string,preferred?:string){
  const available=projects.filter(item=>item.organization_id===organizationId);
  const remembered=stored('wren.project.'+userId+'.'+organizationId)
    ??(organizationId===defaultOrganization?stored('wren.project.'+userId):undefined);
  return available.find(item=>item.id===preferred)?.id
    ??available.find(item=>item.id===remembered)?.id
    ??available.find(item=>item.is_default)?.id
    ??available.find(item=>item.name===demoProjectName&&item.active_release_id)?.id
    ??available[0]?.id;
}

const projectSettingsPattern=/^\/projects\/([A-Za-z0-9_-]+)\/settings\/project\/(general|access-control|data-connection|danger-zone|thread-tracing)\/?(?:[?#].*)?$/;
const sectionByPath={'general':'general','access-control':'access','data-connection':'data-connection','danger-zone':'project-danger','thread-tracing':'discussions'};
const organizationSettingsPattern=/^\/projects\/([A-Za-z0-9_-]+)\/settings\/organization\/(general|members|activity-log|api-keys|mcp|danger-zone)\/?(?:[?#].*)?$/;
const agentSettingsPattern=/^\/projects\/([A-Za-z0-9_-]+)\/settings\/agent\/(models|skills|memories)\/?(?:[?#].*)?$/;
const userSettingsPattern=/^\/projects\/([A-Za-z0-9_-]+)\/settings\/user\/(profile|danger-zone)\/?(?:[?#].*)?$/;
const knowledgePattern=/^\/projects\/([^/#?]+)\/knowledge\/file-explorer\/?(?:[?#].*)?$/;
function knowledgePath(id:string,path=''){
  return '/projects/'+encodeURIComponent(id)+'/knowledge/file-explorer'+(path?'#'+path.split('/').map(encodeURIComponent).join('/'):'');
}
function knowledgeHash(url:string){
  const hash=url.indexOf('#');
  if(hash<0)return '';
  try{return decodeURIComponent(url.slice(hash+1));}catch{return '';}
}
const apiManagementPattern=/^\/projects\/([A-Za-z0-9_-]+)\/api-management\/(history|keys|docs|debug|examples)\/?(?:[?#].*)?$/;
const modelingPattern=/^\/projects\/([A-Za-z0-9_-]+)\/(modeling|recommend-semantics|recommend-relationships)\/?(?:[?#].*)?$/;
const modelingPath=(id:string,route:ModelingRoute='modeling')=>'/projects/'+encodeURIComponent(id)+'/'+route;
const apiManagementPath=(id:string,tab:ApiManagementTab='history')=>'/projects/'+encodeURIComponent(id)+'/api-management/'+tab;
const projectHomePattern=/^\/projects\/([A-Za-z0-9_-]+)\/home\/?(?:[?#].*)?$/;
const dataSetupPattern=/^\/projects\/([A-Za-z0-9_-]+)\/setup\/(connection|upload-csv)\/?(?:[?#].*)?$/;
const dataSetupPath=(id:string,route='connection')=>'/projects/'+encodeURIComponent(id)+'/setup/'+route;
const threadPath=/^\/projects\/([A-Za-z0-9_-]+)\/(?:threads|home)\/([A-Za-z0-9_-]+)\/?(?:[?#].*)?$/;
const projectSettingsPath=(projectId:string,section:string,tab:AccessTab='members',orgTab:OrganizationTab='members',activityTab:ActivityTab='web')=>{
  if(section==='profile'||section==='user-danger')
    return '/projects/'+encodeURIComponent(projectId)+'/settings/user/'+(section==='profile'?'profile':'danger-zone');
  if(section==='model-config'||section==='memory'||section==='home-skills')
    return '/projects/'+encodeURIComponent(projectId)+'/settings/agent/'+(section==='model-config'?'models':section==='memory'?'memories':'skills');
  if(section==='org-general')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/general';
  if(section==='org-members')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/members'+(orgTab==='groups'?'?tab=groups':'');
  if(section==='org-api')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/api-keys';
  if(section==='org-mcp')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/mcp';
  if(section==='org-danger')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/danger-zone';
  if(section==='org-audit')return '/projects/'+encodeURIComponent(projectId)+'/settings/organization/activity-log'+(activityTab==='api'?'?tab=api-activity':'');
  const slug=Object.keys(sectionByPath).find(path=>sectionByPath[path]===section)||'general';
  return '/projects/'+encodeURIComponent(projectId)+'/settings/project/'+slug+(section==='access'?'?tab='+tab:'');
};

// Resolve only projects in the signed-in user's navigation data.
function findProject(list:NavigationProject[],key?:string){
  return list.find(item=>item.id===key||item.public_id===key);
}

function publicPath(path:string,list:NavigationProject[]){
  return path.replace(/^\/projects\/([^/]+)\//,(prefix,key)=>{
    const match=findProject(list,key);
    return match?'/projects/'+match.public_id+'/':prefix;
  });
}

export default function Home(){
  const router=useRouter();
  const [projects,setProjects]=useState<NavigationProject[]>([]);
  const linkedSettings=router.isReady?router.asPath.match(projectSettingsPattern):null;
  const linkedThread=router.isReady?router.asPath.match(threadPath):null;
  const linkedHome=router.isReady?router.asPath.match(projectHomePattern):null;
  const linkedSetup=router.isReady?router.asPath.match(dataSetupPattern):null;
  const linkedOrganization=router.isReady?router.asPath.match(organizationSettingsPattern):null;
  const linkedAgent=router.isReady?router.asPath.match(agentSettingsPattern):null;
  const linkedUser=router.isReady?router.asPath.match(userSettingsPattern):null;
  const linkedKnowledge=router.isReady?router.asPath.match(knowledgePattern):null;
  const linkedApi=router.isReady?router.asPath.match(apiManagementPattern):null;
  const linkedModeling=router.isReady?router.asPath.match(modelingPattern):null;
  const modelingRoute=(linkedModeling?.[2]||'modeling') as ModelingRoute;
  const apiTab:ApiManagementTab=(linkedApi?.[2] as ApiManagementTab)||'history';
  const settingsKey=linkedSettings?.[1]||linkedOrganization?.[1]||linkedAgent?.[1]||linkedUser?.[1];
  const settingsProjectId=findProject(projects,settingsKey)?.id||settingsKey;
  const linkedKey=settingsKey||linkedSetup?.[1]||linkedKnowledge?.[1]||linkedApi?.[1]||linkedModeling?.[1]||linkedThread?.[1]||linkedHome?.[1];
  const linkedProjectId=findProject(projects,linkedKey)?.id||linkedKey;
  const threadId=linkedThread?.[2];
  const linkedSection=linkedUser?(linkedUser[2]==='profile'?'profile':'user-danger'):linkedAgent?(linkedAgent[2]==='models'?'model-config':linkedAgent[2]==='memories'?'memory':'home-skills'):linkedOrganization?(({'activity-log':'org-audit','api-keys':'org-api','danger-zone':'org-danger'}[linkedOrganization[2]]||'org-'+linkedOrganization[2])):sectionByPath[linkedSettings?.[2]]||'general';
  const rawTab=new URLSearchParams(router.asPath.split('?')[1]?.split('#')[0]||'').get('tab');
  const accessTab=accessTabs.find(item=>item.key===rawTab)?.key||'members';
  const orgTab:OrganizationTab=rawTab==='groups'?'groups':'members';
  const activityTab:ActivityTab=rawTab==='api-activity'?'api':'web';
  const [user,setUser]=useState<any>();
  const [loading,setLoading]=useState(true);
  const [organizations,setOrganizations]=useState<Organization[]>([]);
  const [selection,setSelection]=useState<Selection>({});
  const {organizationId,projectId:pid}=selection;
  const organization=organizations.find(item=>item.id===organizationId);
  const organizationProjects=projects.filter(item=>item.organization_id===organizationId);
  const [project,setProject]=useState<any>();
  const [activePage,setPage]=useState('query');
  const page=settingsProjectId?'settings':linkedSetup?'setup':linkedKnowledge?'knowledge':linkedApi?'api':linkedModeling?'models':linkedThread||linkedHome?'query':activePage;
  const [navigationLoaded,setNavigationLoaded]=useState(false);
  const [question,setQuestion]=useState('');
  const [scope,setScope]=useState<any>();
  const [setupProject,setSetupProject]=useState<string>();
  const [firstQuery,setFirstQuery]=useState(false);
  const [settingsTab,setSettingsTab]=useState('general');
  const [accountOpen,setAccountOpen]=useState(false);
  const [signingOut,setSigningOut]=useState(false);
  const accountTrigger=useRef<HTMLButtonElement>(null);
  const [caps,setCaps]=useState<any>();
  const [create,setCreate]=useState<'project'|'organization'>();
  const [error,setError]=useState('');
  const [loadError,setLoadError]=useState('');
  const admin=user?.role==='admin';
  const owner=admin||project?.access?.role==='owner';
  const manageOrganization=admin||Boolean(organization?.can_manage_members);
  const contributor=project?.access?.role==='contributor';
  const visiblePrimary=primary.filter(([key])=>!(key==='models'&&project?.access?.modeling===false||
    key==='knowledge'&&project?.access?.knowledge===false));

  function changeAddress(path:string) {
    path=publicPath(path,projects);
    if(router.asPath!==path)
      void router.push(router.pathname,path,{shallow:true,scroll:false}).catch(error=>message.error(error.message));
  }

  function navigate(next:string, tab='general'){
    if(next==='setup'&&pid){changeAddress(dataSetupPath(pid));return;}
    if(next==='knowledge'&&pid){
      const readme=project?.id===pid&&project.knowledge?.some((file:{path:string})=>file.path==='README.md');
      changeAddress(knowledgePath(pid,readme?'README.md':''));
      return;
    }
    if(next==='api'&&pid){changeAddress(apiManagementPath(pid));return;}
    if(next==='models'&&pid){changeAddress(modelingPath(pid));return;}
    if(next==='settings'&&['general','access','users','data-connection','project-danger','discussions','model-config','home-skills','memory','profile','user-danger','org-general','org-members','org-audit','org-api','org-mcp','org-danger'].includes(tab)&&pid){
      const allowed=['memory','profile','user-danger','org-danger'].includes(tab)||(tab==='org-members'?manageOrganization:['org-general','org-audit','org-api','org-mcp','org-danger','model-config','home-skills'].includes(tab)?admin:owner);
      const section=!allowed||tab==='users'?'access':tab;
      changeAddress(projectSettingsPath(pid,section));
      return;
    }
    if(next==='query'){setScope(undefined);setQuestion('');}
    if(next==='settings')setSettingsTab(tab);
    setPage(next);
    if(next==='query'&&pid)changeAddress('/projects/'+pid+'/home');
    else if(linkedProjectId)changeAddress('/home');
  }

  const refreshCaps=async()=>setCaps(await api('/capabilities'));
  function select(organizationId:string,projectId?:string){
    remember('wren.organization.'+user.id,organizationId);
    if(projectId)remember('wren.project.'+user.id+'.'+organizationId,projectId);
    setScope(undefined);setQuestion('');
    if(pid!==projectId)setProject(undefined);
    setSelection({organizationId,projectId});
  }

  const navigationVersion=useRef(0);
  const metadataSaved=async(kind:'project'|'organization',record:NavigationProject|Organization)=>{
    ++navigationVersion.current;
    if(kind==='project'){
      setProject((current:any)=>current?.id===record.id?{...current,...record}:current);
      setProjects(list=>list.map(item=>item.id===record.id?{...item,name:record.name}:item));
    }else{
      setOrganizations(list=>list.map(item=>item.id===record.id?{...item,name:record.name}:item));
    }
    remember('wren.metadata.'+user.id,String(Date.now()));
  };
  const loadNavigation=async(initial=false)=>{
    const version=++navigationVersion.current;
    const [list,items]:[NavigationProject[],Organization[]]=await Promise.all([api('/projects'),api('/organizations')]);
    if(version!==navigationVersion.current)return;
    setProjects(list);setOrganizations(items);
    setSelection(current=>{
      const linked=initial?findProject(list,linkedKey):undefined;
      const requested=linked?.organization_id??current.organizationId??stored('wren.organization.'+user.id);
      const organizationId=items.find(item=>item.id===requested)?.id??items[0]?.id;
      const projectId=linked?.id??current.projectId;
      return {organizationId,projectId:organizationId?chooseProject(list,organizationId,user.id,projectId):undefined};
    });
    setNavigationLoaded(true);
  };
  useEffect(()=>{
    if(!user)return;
    const sync=(e:StorageEvent)=>{
      if(e.key!=='wren.metadata.'+user.id)return;
      loadNavigation().catch(error=>message.error(error.message));
    };
    window.addEventListener('storage',sync);
    return ()=>window.removeEventListener('storage',sync);
  },[user]);
  useEffect(()=>{
    const item=projects.find(entry=>entry.id===pid);
    if(item)setProject((current:any)=>current?.id===pid&&current.name!==item.name?{...current,name:item.name}:current);
  },[projects,pid]);
  const reload=async()=>{
    if(pid){
      const data=await api('/projects/'+pid);
      setProject((current:any)=>current?.id===pid?data:current);
    }
    await loadNavigation();
  };
  useEffect(()=>{
    if(!user||!navigationLoaded||!router.isReady)return;
    const current=router.asPath;
    const canonical=current==='/home'&&pid&&page==='query'?publicPath('/projects/'+pid+'/home',projects):publicPath(current,projects);
    if(canonical!==current)void router.replace(router.pathname,canonical,{shallow:true,scroll:false})
      .catch(error=>{if(!error.cancelled)message.error(error.message);});
  },[user,navigationLoaded,router.isReady,router.asPath,projects,pid,page]);
  useEffect(()=>{
    api('/auth/me').then(u=>{setUser(u);setCSRF(u.csrf)})
      .catch(e=>{if(e.status!==401)setLoadError(e.message);}).finally(()=>setLoading(false));
  },[]);
  useEffect(()=>{
    if(!user||!router.isReady)return;
    loadNavigation(true).catch(e=>setLoadError(e.message));
    refreshCaps().catch(e=>message.error(e.message));
  },[user,router.isReady]);
  useEffect(()=>{
    if(!user||!linkedProjectId||pid===linkedProjectId)return;
    const linked=projects.find(item=>item.id===linkedProjectId);
    if(linked)select(linked.organization_id,linked.id);
  },[user,linkedProjectId,projects]);
  useEffect(()=>{
    let current=true;
    setProject(undefined);
    if(pid){
      setLoadError('');
      api('/projects/'+pid).then(data=>{if(current)setProject(data);})
        .catch(e=>{if(current)setLoadError(e.message);});
    }
    return ()=>{current=false;};
  },[pid]);

  if(loading)return <div className="empty"><Spin/></div>;
  if(!user)return <div className="login"><h1>Wren Context</h1><p className="muted">面向 WrenAI 0.18.0 的数据工作台</p>
    {(loadError||error)&&<Alert showIcon type="error" message={error||loadError}/>}
    <Form layout="vertical" onFinish={async values=>{
      try{const u=await api('/auth/login','POST',values);setUser(u);setCSRF(u.csrf);setError('');setLoadError('')}
      catch(e){setError(e.message)}
    }}>
      <Form.Item name="name" label="用户名" rules={[{required:true}]}><Input autoComplete="username"/></Form.Item>
      <Form.Item name="password" label="密码" rules={[{required:true}]}><Input.Password autoComplete="current-password"/></Form.Item>
      <Button type="primary" htmlType="submit" block>登录</Button>
    </Form><p className="muted">首次部署的管理员凭据由服务器生成。</p>
  </div>;

  const projectProps={project,reload,admin,onFirstQuery:()=>setFirstQuery(true),
    onAsk:(name:string,kind='model')=>{
      setScope({kind,name});setQuestion('仅围绕'+(kind==='metric'?'指标 ':'模型 ')+name+' 提问：');setPage('query');
      if(linkedKnowledge||linkedModeling)changeAddress('/home');
    }};
  const activeLabel=[...primary,...secondary].find(([key])=>key===page)?.[1];
  let content;
  if(linkedProjectId&&(navigationLoaded&&!projects.some(item=>item.id===linkedProjectId)||
    project?.id===settingsProjectId&&(linkedSection==='org-members'?!manageOrganization:['org-general','org-audit','org-api','org-mcp','model-config','home-skills'].includes(linkedSection)?!admin:!['access','memory','profile','user-danger','org-danger'].includes(linkedSection)&&!owner))){
    content=<div className="empty"><Alert showIcon type="warning" message={threadId?"无法访问该讨论串。":"无法访问该项目的设置。"}/></div>;
  }else if(!project||project.id!==pid||(linkedProjectId&&linkedProjectId!==pid)){
    content=<div className="empty">{loadError
      ? <Alert showIcon type="error" message={loadError} action={<Button onClick={()=>location.reload()}>重新加载</Button>}/>
      : pid ? <Spin/> : !navigationLoaded ? <Spin/> : admin&&organization ? null : '尚未分配项目，请联系管理员。'}</div>;
  }else if(page==='query'){
    content=<Query key={threadId?pid+":"+threadId:linkedHome?pid+":home":pid} {...projectProps} canSetup={owner} initialThreadId={threadId} startAtHome={Boolean(linkedHome)} clearThreadLink={()=>changeAddress("/home")} initialQuestion={question} initialScope={scope}
      capabilities={caps} accountId={user.id} accountName={user.name} onNavigate={navigate}/>;
  }else if(page==='settings'){
    content=<SettingsWorkspace key={pid} metadataSaved={metadataSaved} project={project} organization={organization} projects={projects}
      section={settingsProjectId?linkedSection:settingsTab} onSectionChange={section=>navigate('settings',section)}
      accountId={user.id} instanceAdmin={admin} accessTab={accessTab}
      onAccessTabChange={tab=>changeAddress(projectSettingsPath(pid,'access',tab))}
      orgTab={orgTab} onOrgTabChange={tab=>changeAddress(projectSettingsPath(pid,'org-members','members',tab))}
      activityTab={activityTab} onActivityTabChange={tab=>changeAddress(projectSettingsPath(pid,'org-audit','members','members',tab))}
      reload={reload} refreshCaps={refreshCaps} onSetup={()=>navigate('setup')}
      onReset={()=>{setQuestion('');setScope(undefined);changeAddress('/projects/'+encodeURIComponent(pid)+'/home');}}/>;
  }else if(page==='setup'){
    content=owner?<DataConnectionSetup key={pid} project={project}
      route={linkedSetup?.[2]==='upload-csv'?'upload-csv':'connection'}
      go={route=>changeAddress(dataSetupPath(pid,route))}
      onSettings={()=>navigate('settings','data-connection')}
      onComplete={async()=>{
        const home='/projects/'+encodeURIComponent(project.public_id)+'/home';
        const current=()=>window.location.pathname===router.asPath.split(/[?#]/)[0];
        try{
          await reload();
          if(!current())return;
          setQuestion('');setScope(undefined);
          await router.replace(router.pathname,home,{shallow:true,scroll:false});
        }catch(error){
          // The setup has committed. Never ask the user to submit it again.
          if(!error.cancelled&&current())window.location.replace(home);
        }
      }}/>:
      <Alert type="info" message="数据连接由项目所有者管理。"/>;
  }else if(page==='knowledge'){
    content=project.access?.knowledge===false?<Alert message="当前角色无法访问知识"/>:
      <Knowledge key={pid} {...projectProps} admin={owner} canEdit={owner||contributor}
        selected={knowledgeHash(router.asPath)} onSelect={(path:string)=>changeAddress(knowledgePath(pid,path))}/>;
  }else if(page==='api'){
    content=<ApiManagement key={pid} workspace={project} tab={apiTab} canManage={owner} publishState={project}
      onChange={tab=>changeAddress(apiManagementPath(pid,tab))}/>;
  }else if(page==='models'){
    content=project.access?.modeling===false?<Alert message="当前角色无法访问建模"/>:
      <ModelingWorkspace key={pid} {...projectProps} admin={owner} canEdit={owner||contributor}
        route={modelingRoute} navigate={route=>changeAddress(modelingPath(pid,route))} onHome={()=>navigate('query')}/>;
  }else{
    const views={
      connection:<Connection {...projectProps} admin={owner}/>, dashboards:<Dashboards {...projectProps}/>,
      security:<ProjectSecurity project={project} admin={admin} onNavigate={navigate}/>,
    };
    content=<PageLayout title={activeLabel||''} description={descriptions[page]}><div className="panel" key={pid}>
      {admin&&page==='connection'&&(!project.active_release_id||setupProject===pid)&&!firstQuery&&
        <SetupGuide project={project} go={navigate} queryDone={firstQuery} openImport={()=>navigate('settings','export')}/>}
      {views[page]}
    </div></PageLayout>;
  }

  return <Layout className={'workspace context-shell'+(['knowledge','api','models'].includes(page)?' context-shell--viewport':'')}>
    <header className="context-header">
      <div className="context-header-start">
        <button type="button" className="context-wordmark" onClick={()=>navigate('query')}>
          <img src="/wren-context-mark.svg" alt="" width="28" height="28"/> Wren Context
        </button>
        <WorkspaceNavigation organizations={organizations} organization={organization} projects={organizationProjects}
          projectId={pid} selectOrganization={id=>{
            if(id===organizationId)return;
            const projectId=chooseProject(projects,id,user.id);
            select(id,projectId);
            if(settingsProjectId)changeAddress(projectId?projectSettingsPath(projectId,linkedSection,accessTab,orgTab,activityTab):'/home');
            else if(linkedKnowledge)changeAddress(projectId?knowledgePath(projectId):'/home');
            else if(linkedApi)changeAddress(projectId?apiManagementPath(projectId,apiTab):'/home');
            else if(linkedModeling)changeAddress(projectId?modelingPath(projectId):'/home');
            else if(linkedSetup)changeAddress(projectId?projectSettingsPath(projectId,'data-connection'):'/home');
            else if(threadId||linkedHome)changeAddress(projectId?'/projects/'+projectId+'/home':'/home');
          }}
          selectProject={id=>{
            if(!organizationId||id===pid)return;
            select(organizationId,id);
            if(settingsProjectId)changeAddress(projectSettingsPath(id,linkedSection,accessTab,orgTab,activityTab));
            else if(linkedKnowledge)changeAddress(knowledgePath(id));
            else if(linkedApi)changeAddress(apiManagementPath(id,apiTab));
            else if(linkedModeling)changeAddress(modelingPath(id));
            else if(linkedSetup)changeAddress(projectSettingsPath(id,'data-connection'));
            else if(threadId||linkedHome)changeAddress('/projects/'+id+'/home');
          }}
          newOrganization={admin?()=>setCreate('organization'):undefined}
          newProject={admin?()=>setCreate('project'):undefined}/>
      </div>
      <nav className="context-primary-nav" aria-label="项目导航">
        {visiblePrimary.map(([key,label])=><button type="button" key={key} aria-current={key===page?'page':undefined}
          onClick={()=>navigate(key)}>{label}</button>)}
      </nav>
      <div className="context-header-account">
        <Popover trigger="click" placement="bottomRight" overlayClassName="context-account-popover"
          open={accountOpen} onOpenChange={setAccountOpen} destroyTooltipOnHide
          content={<section id="context-account-panel" role="dialog" aria-label="账户信息" onKeyDown={event=>{
            if(event.key==='Escape'){event.stopPropagation();setAccountOpen(false);accountTrigger.current?.focus();}
          }}>
            <dl className="context-account-details">
              <div><dt>登录身份</dt><dd>{user.name}</dd></div>
              <div><dt>当前组织</dt><dd>{organization?.name||'未选择组织'}</dd></div>
            </dl>
            <Button type="text" className="context-account-logout" loading={signingOut} onClick={async ()=>{
              setSigningOut(true);
              try{await api('/auth/logout','POST',{});location.reload()}
              catch(e){message.error(e.message);setSigningOut(false);}
            }}>退出登录</Button>
          </section>}>
          <button ref={accountTrigger} type="button" className="context-account-trigger" aria-label="账户菜单"
            aria-haspopup="dialog" aria-expanded={accountOpen} aria-controls={accountOpen?'context-account-panel':undefined}>
            <span className="context-account-avatar" aria-hidden="true">{Array.from(String(user.name))[0]?.toUpperCase()}</span>
          </button>
        </Popover>
      </div>
    </header>
    <main className={page==='query'?'context-home':page==='setup'?'source-setup-main':page==='models'?'context-modeling':(page==='settings'||page==='api'||page==='knowledge')?'context-settings':'work-content context-module'}>{content}</main>
    {user&&<Button type="text" className="context-settings-launch" icon={<SettingOutlined/>} title="设置"
      aria-label="设置" aria-current={page==='settings'?'page':undefined}
      disabled={!project||project.id!==pid} onClick={()=>navigate('settings')}/>}
    {create&&<WorkspaceCreate kind={create} organization={organization}
      onClose={()=>setCreate(undefined)}
      onCreated={(item,org)=>{
        ++navigationVersion.current;
        if(org)setOrganizations(current=>[...current,org]);
        setProjects(current=>[...current,item]);
        select(item.organization_id,item.id);
        setSetupProject(undefined);setFirstQuery(false);setPage('query');
        setCreate(undefined);
        changeAddress(org?'/projects/'+item.public_id+'/home':dataSetupPath(item.public_id));
      }}/>}
  </Layout>;
}
