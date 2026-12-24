import {useRef,useState} from 'react';
import {CheckOutlined,DownOutlined,PlusOutlined} from '@ant-design/icons';
import {Input,Popover} from 'antd';

export type Organization={id:string;public_id:string;name:string;timezone?:string;can_manage_members?:boolean};
export type NavigationProject={id:string;public_id:string;name:string;organization_id:string;active_release_id?:string;project_type?:"agent"|"classic";is_default?:boolean};

export default function WorkspaceNavigation({
  organizations,organization,projects,projectId,selectOrganization,selectProject,newOrganization,newProject,
}:{
  organizations:Organization[];organization?:Organization;projects:NavigationProject[];projectId?:string;
  selectOrganization:(id:string)=>void;selectProject:(id:string)=>void;
  newOrganization?:()=>void;newProject?:()=>void;
}){
  const [open,setOpen]=useState<'organization'|'project'>();
  const [search,setSearch]=useState('');
  const organizationButton=useRef<HTMLButtonElement>(null);
  const projectButton=useRef<HTMLButtonElement>(null);
  const project=projects.find(item=>item.id===projectId);
  const matches=projects.filter(item=>item.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  const badge=(name:string)=> <span aria-hidden="true" className="organization-avatar">{Array.from(name)[0]?.toUpperCase()}</span>;
  function closeMenu(){
    const button=open==='organization'?organizationButton:projectButton;
    setOpen(undefined);
    button.current?.focus();
  }
  return <div className="context-project-picker" onKeyDown={event=>{
    if(event.key==='Escape'&&open){event.stopPropagation();closeMenu();}
  }}>
    <Popover trigger="click" placement="bottomLeft" open={open==='organization'}
      onOpenChange={visible=>setOpen(current=>visible?'organization':current==='organization'?undefined:current)}
      overlayClassName="context-picker-popover" destroyTooltipOnHide
      content={<section role="dialog" aria-label="组织菜单" id="context-organizations">
        <div className="context-picker-label">组织</div>
        {newOrganization&&<button type="button" className="context-picker-create" onClick={()=>{setOpen(undefined);newOrganization();}}>
          <PlusOutlined aria-hidden="true"/> 新建组织
        </button>}
        <ul>
          {organizations.map(item=><li key={item.id}>
            <button type="button" aria-current={item.id===organization?.id?'true':undefined}
              onClick={()=>{selectOrganization(item.id);closeMenu();}}>
              {badge(item.name)}<span>{item.name}</span>
              {item.id===organization?.id&&<CheckOutlined aria-hidden="true"/>}
            </button>
          </li>)}
          {!organizations.length&&<li className="context-picker-empty">暂无可用组织</li>}
        </ul>
      </section>}>
      <button ref={organizationButton} type="button" className="context-picker-trigger" aria-label="当前组织"
        aria-controls={open==='organization'?'context-organizations':undefined} aria-expanded={open==='organization'}
        aria-haspopup="dialog" title={organization?.name}>
        {organization&&badge(organization.name)}<span>{organization?.name||'组织'}</span><DownOutlined aria-hidden="true"/>
      </button>
    </Popover>
    <span aria-hidden="true" className="context-picker-separator">/</span>
    <Popover trigger="click" placement="bottomLeft" open={open==='project'}
      onOpenChange={visible=>{
        if(visible)setSearch('');
        setOpen(current=>visible?'project':current==='project'?undefined:current);
      }} overlayClassName="context-picker-popover" destroyTooltipOnHide
      content={<section role="dialog" aria-label="项目菜单" id="context-projects">
        <div className="context-picker-label">项目</div>
        <div className="context-picker-search">
          <Input autoFocus value={search} placeholder="搜索项目…" aria-label="搜索项目"
            onChange={event=>setSearch(event.target.value)}/>
        </div>
        {newProject&&organization&&<button type="button" className="context-picker-create" onClick={()=>{setOpen(undefined);newProject();}}>
          <PlusOutlined aria-hidden="true"/> 新项目
        </button>}
        <ul>
          {matches.map(item=><li key={item.id}>
            <button type="button" title={item.name} aria-current={item.id===projectId?'true':undefined}
              onClick={()=>{selectProject(item.id);closeMenu();}}>
              <span>{item.name}</span><span className="picker-project-type">{item.project_type==='classic'?'Classic':'智能体功能'}</span>{item.id===projectId&&<CheckOutlined aria-hidden="true"/>}
            </button>
          </li>)}
          {!matches.length&&<li className="context-picker-empty">{search.trim()?'没有匹配的项目':'暂无项目'}</li>}
        </ul>
      </section>}>
      <button ref={projectButton} type="button" className="context-picker-trigger context-project-trigger" aria-label="当前项目"
        aria-controls={open==='project'?'context-projects':undefined} aria-expanded={open==='project'}
        aria-haspopup="dialog" title={project?.name}>
        <span>{project?.name||'选择项目'}</span><DownOutlined aria-hidden="true"/>
      </button>
    </Popover>
  </div>;
}
