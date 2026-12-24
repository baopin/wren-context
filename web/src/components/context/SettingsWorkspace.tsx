import {useState} from 'react';
import {Button,Tooltip,Tabs} from 'antd';
import {InfoCircleOutlined,MenuFoldOutlined,MenuUnfoldOutlined} from '@ant-design/icons';
import ProjectDataConnection from './ProjectDataConnection';
import WorkspaceAction from './WorkspaceAction';
import ProjectDangerZone from './ProjectDangerZone';
import HomeModelSettings from './HomeModelSettings';
import Settings from './Settings';
import HomeSkillSettings from './HomeSkillSettings';
import AgentMemorySettings from './AgentMemorySettings';
import UserDangerZone from './UserDangerZone';
import DiscussionTracking from './DiscussionTracking';
import OrganizationAudit,{type ActivityTab} from './OrganizationAudit';
import OrganizationApiKeys from './OrganizationApiKeys';
import OrganizationMcp from './OrganizationMcp';
import ProjectAccessSettings,{type AccessTab} from './ProjectAccessSettings';
import OrganizationMembers,{type OrganizationTab} from './OrganizationMembers';
import type {Organization} from './WorkspaceNavigation';
import {OrganizationGeneral,ProjectGeneral,UserProfile} from './SettingsMetadata';
import type {MetadataProject as Project} from './SettingsMetadata';

const groups=[
  {title:'项目',items:[['general','常规'],['access','访问控制'],['data-connection','数据连接'],['discussions','讨论串追踪'],['project-danger','危险区域']]},
  {title:'组织',items:[['org-general','常规'],['org-members','成员'],['org-audit','活动日志'],['org-api','组织 API 密钥'],['org-mcp','MCP'],['org-danger','危险区域']]},
  {title:'智能体功能',items:[['model-config','模型'],['home-skills','技能'],['memory','记忆']]},
  {title:'用户',items:[['profile','个人资料'],['user-danger','危险区域']]},
];
const scopeHints:Record<string,string>={
  '项目':'仅应用于此项目。组织中的其他项目保留各自的设置。',
  '组织':'应用于整个组织：组织内的每个项目和每位成员。',
  '智能体功能':'应用于此项目的智能体：它能做什么，以及在讨论串之间记住什么。',
  '用户':'仅应用于你的账号，涵盖你所属的每个组织。',
};
const aliases={
  model:'model-config','home-models':'model-config',users:'access',audit:'org-audit',
};

export default function SettingsWorkspace({project,organization,projects,section,onSectionChange,reload,metadataSaved,refreshCaps,accountId,instanceAdmin,accessTab,onAccessTabChange,orgTab,onOrgTabChange,activityTab,onActivityTabChange,onSetup,onReset}:{
  project:Project;organization?:Organization;projects:Project[];section:string;
  metadataSaved:(kind:"project"|"organization",record:Project|Organization)=>Promise<void>;
  onSectionChange:(key:string)=>void;reload:()=>Promise<void>;refreshCaps:()=>Promise<void>;
  accountId:string;instanceAdmin:boolean;accessTab:AccessTab;onAccessTabChange:(tab:AccessTab)=>void;
  orgTab:OrganizationTab;onOrgTabChange:(tab:OrganizationTab)=>void;
  activityTab:ActivityTab;onActivityTabChange:(tab:ActivityTab)=>void;
  onSetup:()=>void;onReset:()=>void;
}){
  const projectOwner=project.access?.role==='owner'||instanceAdmin;
  const sections=instanceAdmin?groups:groups.slice(0,1).map(group=>({
    ...group,items:group.items.filter(([key])=>projectOwner||key==='access'),
  }));
  if(!instanceAdmin&&organization){
    const items=organization.can_manage_members?[['org-members','成员']]:[];
    items.push(['org-danger','危险区域']);
    sections.push({title:'组织',items});
  }
  if(!instanceAdmin){
    sections.push({title:'智能体功能',items:[['memory','记忆']]});
    sections.push(groups[3]);
  }
  const resolved=aliases[section]||section;
  const selected=instanceAdmin||sections.some(group=>group.items.some(([key])=>key===resolved))?resolved:'access';
  const title=groups.flatMap(group=>group.items).find(([key])=>key===selected)?.[1]||({budgets:'执行预算',releases:'发布与回滚',export:'项目与备份','model-config':'模型服务'}[selected]||'常规');
  const [sidebarOpen,setSidebarOpen]=useState(true);
  const orgId=organization?.id;

  const legacy=(key:string)=><Settings key={key} project={project} reload={reload} refreshCaps={refreshCaps} initialTab={key}/>;

  let content;
  switch(selected){
    case 'access':
      content=<ProjectAccessSettings openGroups={instanceAdmin||organization?.can_manage_members?()=>onOrgTabChange('groups'):undefined} projectId={project.id} accountId={accountId} tab={accessTab}
        onTabChange={onAccessTabChange} reload={reload}/>;
      break;
    case 'budgets':
      content=legacy('budgets');
      break;
    case 'data-connection':
      content=<ProjectDataConnection project={project} reload={reload} canManage={projectOwner} onSetup={onSetup}
        onReset={()=>onSectionChange('project-danger')}/>;
      break;
    case 'discussions':
      content=<DiscussionTracking key={project.id} projectId={project.id} publicId={project.public_id}/>;
      break;
    case 'project-danger':
      content=<ProjectDangerZone project={project} reload={reload} onReset={onReset}/>;
      break;
    case 'releases':
    case 'export':
      content=legacy(selected);
      break;
    case 'org-general':
      content=organization&&<OrganizationGeneral key={organization.id} organization={organization} reload={record=>metadataSaved('organization',record)}/>;
      break;
    case 'org-members':
      content=orgId&&<OrganizationMembers key={orgId} organizationId={orgId} accountId={accountId}
        tab={orgTab} onTabChange={onOrgTabChange}/>;
      break;
    case 'org-audit':
      content=orgId&&<OrganizationAudit key={orgId} organizationId={orgId} tab={activityTab} onTabChange={onActivityTabChange}/>;
      break;
    case 'org-api':
      content=organization&&<OrganizationApiKeys key={orgId} scope="组织" workspace={organization} projectNumber={project.public_id}/>;
      break;
    case 'model-config':
      content=<Tabs items={[
        {key:'reasoning',label:'推理大模型',children:<>{legacy('model')}<h3>备用推理模型</h3>{legacy('home-models')}</>},
        {key:'embedding',label:'Embedding 大模型',children:<HomeModelSettings embedding/>},
      ]}/>;
      break;
    case 'org-mcp':
      content=orgId&&<OrganizationMcp key={orgId} organizationId={orgId}/>;
      break;
    case 'org-danger':
      content=organization&&<>
        <p className="project-danger-note">退出只影响你的访问权限。删除会影响组织中的所有成员。</p>
        <div className="project-danger-actions organization-danger-actions">
          <WorkspaceAction action="退出组织" record={organization} />
          {instanceAdmin&&<WorkspaceAction action="删除组织" record={organization}/>}
        </div>
      </>;
      break;
    case 'home-skills':
      content=<HomeSkillSettings key={project.id} projectId={project.id}/>;
      break;
    case 'memory':
      content=<AgentMemorySettings key={project.id} projectId={project.id}/>;
      break;
    case 'profile':
      content=<UserProfile projectId={project.public_id||project.id}/>;
      break;
    case 'user-danger':
      content=<UserDangerZone/>;
      break;
    default:
      content=<ProjectGeneral project={project} reload={record=>metadataSaved('project',record)}/>;
  }

  return <div className={'settings-workspace'+(sidebarOpen?'':' settings-sidebar-collapsed')}>
    <aside className="settings-sidebar" aria-label="设置侧栏">
      {sidebarOpen&&<nav aria-label="设置导航">{sections.map(group=><section key={group.title} aria-label={group.title}>
        <h2>{group.title}
          <Tooltip title={scopeHints[group.title]} placement="right" trigger={['hover','focus']}
            overlayClassName="settings-scope-tooltip" color="#263238" align={{offset:[2,0]}}
            destroyTooltipOnHide getPopupContainer={trigger=>trigger.ownerDocument.body}>
            <button type="button" className="settings-scope-info" aria-label={group.title+'设置的影响范围'}>
              <InfoCircleOutlined aria-hidden="true"/>
            </button>
          </Tooltip>
        </h2>
        {group.items.map(([key,label])=><button key={key} type="button" aria-current={key===selected?'page':undefined}
          onClick={()=>onSectionChange(key)}>{label}</button>)}
      </section>)}</nav>}
      <div className="settings-sidebar-bottom"><Button type="text"
        aria-label={sidebarOpen?'收起设置侧栏':'展开设置侧栏'} title={sidebarOpen?'收起设置侧栏':'展开设置侧栏'}
        icon={sidebarOpen?<MenuFoldOutlined/>:<MenuUnfoldOutlined/>} onClick={()=>setSidebarOpen(value=>!value)}/></div>
    </aside>
    <section className={['settings-content',selected==='profile'?'settings-user-profile':'',selected==='general'?'settings-project-general':'',selected==='org-general'?'settings-organization-general':'',selected==='org-members'?'settings-organization-members':'',selected==='org-audit'?'settings-organization-audit':'',selected==='org-api'?'settings-organization-keys':'',selected==='org-mcp'?'settings-organization-mcp':'',['org-danger','user-danger'].includes(selected)?'settings-danger-zone':'',selected==='data-connection'?'settings-data-connection':'',selected==='discussions'?'settings-thread-tracing':''].filter(Boolean).join(' ')} aria-label={title} key={selected}>{!['home-skills','memory','org-api'].includes(selected)&&<h1>{title}</h1>}{content}</section>
  </div>;
}
