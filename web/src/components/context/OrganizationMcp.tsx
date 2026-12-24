import {writeClipboard} from './browserSupport';
import {useEffect,useState} from 'react';
import {Alert,Button,Empty,Input,Modal,Popover,Radio,Space,Spin,Switch,Table,message} from 'antd';
import {ApiOutlined,CopyOutlined,SearchOutlined} from '@ant-design/icons';
import {api} from './api';

type Project={id:string;name:string;data_source:string;exposed:boolean};
type Settings={enabled:boolean;default_exposed:boolean;projects:Project[];public_origin?:string};
import {databaseChoices} from './DatabaseFields';
const names={...Object.fromEntries(databaseChoices.map(([id,name])=>[id,name])),duckdb:'DuckDB'};

type FilterKey='project'|'source'|'exposure';

function ProjectSearch({value,onApply}:{value:string;onApply:(value:string)=>void}){
  const [draft,setDraft]=useState(value);
  return <Space direction="vertical" className="mcp-project-search">
    <Input aria-label="搜索项目" placeholder="搜索项目" prefix={<SearchOutlined aria-hidden="true"/>}
      value={draft} onChange={event=>setDraft(event.target.value)}
      onPressEnter={event=>{event.preventDefault();onApply(draft.trim());}} autoFocus/>
    <Space className="mcp-project-search-actions">
      <Button size="small" type="text" disabled={!draft&&!value} onClick={()=>onApply('')}>重置</Button>
      <Button size="small" type="primary" onClick={()=>onApply(draft.trim())}>搜索</Button>
    </Space>
  </Space>;
}

function ColumnFilter({value,onApply,items}:{
  value:string;onApply:(value:string)=>void;items:{value:string;label:string}[];
}){
  return <div className="mcp-column-filter">
    {items.map(item=><Button key={item.value} type="text" aria-pressed={value===item.value}
      onClick={()=>onApply(item.value)}>{item.label}</Button>)}
    <Button type="text" className="mcp-clear-filter" disabled={!value} onClick={()=>onApply('')}>清除筛选</Button>
  </div>;
}

export default function OrganizationMcp({organizationId}:{organizationId:string}){
  const [data,setData]=useState<Settings>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState<string>();
  const [help,setHelp]=useState(false);
  const [localOrigin,setLocalOrigin]=useState('');
  const [activeFilter,setActiveFilter]=useState<FilterKey>();
  const [filters,setFilters]=useState({project:'',source:'',exposure:''});
  const root='/organizations/'+encodeURIComponent(organizationId)+'/mcp';

  useEffect(()=>{
    setLocalOrigin(location.origin);
    let active=true;
    api(root).then(settings=>{if(active)setData(settings);})
      .catch(error=>{if(active)setError(error.message);});
    return ()=>{active=false;};
  },[root]);

  async function update(values:Partial<Pick<Settings,'enabled'|'default_exposed'>>,key:string){
    if(busy)return;
    setBusy(key);
    try{
      const saved=await api(root,'PATCH',values);
      setData(current=>current&&({...current,...saved}));
    }catch(error){message.error(error.message);}
    finally{setBusy(undefined);}
  }

  async function expose(project:Project,exposed:boolean){
    if(busy)return;
    setBusy(project.id);
    try{
      const saved=await api(root+'/projects/'+encodeURIComponent(project.id),'PATCH',{exposed});
      setData(current=>current&&({...current,projects:current.projects.map(row=>row.id===saved.id?saved:row)}));
    }catch(error){message.error(error.message);}
    finally{setBusy(undefined);}
  }

  if(error)return <Alert type="error" showIcon message={error}/>;
  if(!data)return <Spin/>;
  const endpoint=(data.public_origin||localOrigin)+'/api/mcp';
  const localOnly=!data.public_origin&&!!localOrigin&&!/^(localhost|127(\.\d+){3}|\[::1\])$/.test(new URL(localOrigin).hostname);
  const sources=[...new Set(data.projects.map(project=>project.data_source))];
  const projects=data.projects.filter(project=>
    project.name.toLowerCase().includes(filters.project.toLowerCase())&&
    (!filters.source||filters.source===project.data_source)&&
    (!filters.exposure||project.exposed===(filters.exposure==='on')));

  function columnTitle(column:FilterKey,label:string,buttonLabel:string,items: {value:string;label:string}[]=[]){
    const open=activeFilter===column;
    const buttonId='mcp-'+column+'-filter';
    const popupId=buttonId+'-popup';
    const apply=(value:string)=>{
      setFilters(current=>({...current,[column]:value}));
      setActiveFilter(undefined);
      document.getElementById(buttonId)?.focus({preventScroll:true});
    };
    return <span className="mcp-column-title">
      <span>{label}</span>
      <Popover open={open} trigger="click" placement="bottomLeft" destroyTooltipOnHide
        onOpenChange={next=>setActiveFilter(current=>next?column:current===column?undefined:current)}
        content={<div id={popupId} role="dialog" aria-label={buttonLabel} onKeyDown={event=>{
          if(event.key!=='Escape')return;
          event.preventDefault();
          event.stopPropagation();
          setActiveFilter(undefined);
          document.getElementById(buttonId)?.focus({preventScroll:true});
        }}>
          {open&&(column==='project'?<ProjectSearch value={filters.project} onApply={apply}/>:
            <ColumnFilter value={filters[column]} onApply={apply} items={items}/>)}
        </div>}>
        <button id={buttonId} type="button" className="mcp-filter-trigger"
          aria-label={buttonLabel} aria-haspopup="dialog" aria-expanded={open}
          aria-controls={open?popupId:undefined} data-active={Boolean(filters[column])}>
          {column==='project'?<SearchOutlined aria-hidden="true"/>:<span className="mcp-filter-lines" aria-hidden="true"/>}
        </button>
      </Popover>
    </span>;
  }

  return <>
    <section className="organization-mcp-card" aria-label="MCP 连接">
      <span className="organization-mcp-icon" aria-hidden="true"><ApiOutlined/></span>
      <div className="organization-mcp-connection">
        <div className="organization-mcp-switch">
          <div>
            <h2>为该组织启用 MCP</h2>
            <p>让外部 AI 客户端（ChatGPT、Claude）通过你组织的 MCP 端点连接至已公开的项目。</p>
          </div>
          <Switch aria-label="为该组织启用 MCP" checked={data.enabled} loading={busy==='enabled'}
            disabled={Boolean(busy)} onChange={enabled=>void update({enabled},'enabled')}/>
        </div>
        <h3>连接</h3>
        <p>在 Claude 或 ChatGPT 上设置 —— 请<Button type="link" className="organization-keys-inline"
          onClick={()=>setHelp(true)}>按照设置说明操作</Button>。</p>
        {localOnly&&<Alert showIcon type="warning" message="当前 MCP 仅限服务器本机访问"
          description="该局域网地址无法用于外部客户端。管理员需配置可访问的 HTTPS 来源地址（WREN_MCP_PUBLIC_ORIGIN）后再连接。"/>}
        <Input className="organization-mcp-endpoint" aria-label="MCP 端点" readOnly value={endpoint} suffix={
          <Button type="text" size="small" aria-label="复制 MCP 端点" disabled={localOnly} icon={<CopyOutlined/>} onClick={async()=>{
            try{await writeClipboard(endpoint);message.success('已复制');}
            catch{message.error('无法访问剪贴板');}
          }}/>}/>
      </div>
    </section>
    <section className="organization-mcp-projects" aria-label="已公开的项目">
      <h2>已公开的项目</h2>
      <p>选择该端点要公开哪些项目。</p>
      <div className="organization-mcp-default">
        <div>新项目默认值：</div>
        <Radio.Group aria-label="新项目默认值" value={data.default_exposed?'on':'off'} disabled={Boolean(busy)}
          onChange={event=>void update({default_exposed:event.target.value==='on'},'default')}>
          <Radio value="on">已开放</Radio><Radio value="off">不公开</Radio>
        </Radio.Group>
        <p>仅适用于此更改之后创建的项目，现有项目会保持原本的设置。</p>
      </div>
      <Table<Project> className="organization-mcp-table" rowKey="id" dataSource={projects} size="small"
        scroll={{x:500}} pagination={projects.length>20?{pageSize:20}:false}
        locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无数据"/>}}
        columns={[
          {title:columnTitle('project','项目','搜索项目'),dataIndex:'name',ellipsis:true},
          {title:columnTitle('source','数据源','筛选数据源',sources.map(value=>({value,label:names[value]||value}))),
            dataIndex:'data_source',width:'34%',render:value=>names[value]||value},
          {title:columnTitle('exposure','已开放','筛选开放状态',[{value:'on',label:'开启'},{value:'off',label:'关闭'}]),
            width:112,render:(_,project)=><Switch size="small" aria-label={project.name+'的开放状态'} checked={project.exposed}
              loading={busy===project.id} disabled={Boolean(busy)} onChange={exposed=>void expose(project,exposed)}/>},
        ]}/>
    </section>
    <Modal title="MCP 设置说明" open={help} onCancel={()=>setHelp(false)} footer={null}>
      <ol>
        <li>为组织启用 MCP，并开启需要访问的项目。</li>
        <li>在支持远程 MCP 的客户端中添加自定义连接器，输入端点地址，选择 OAuth。</li>
        <li>登录 Wren Context，选择组织并授权。客户端仅能访问当前账号有权访问且已开放的项目。</li>
      </ol>
      {!data.public_origin&&<p>当前端点是本机地址，只能用于本机客户端。云端客户端需要能访问的 HTTPS 地址。</p>}
    </Modal>
  </>;
}
