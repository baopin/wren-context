import {useEffect,useState} from 'react';
import {Alert,Button,Empty,Input,Modal,Radio,Select,Space,Table,Tabs,Tag,message} from 'antd';
import {SearchOutlined} from '@ant-design/icons';
import {api} from './api';

export const accessTabs=[
  {key:'members',label:'管理成员'},
  {key:'groups',label:'管理群组'},
  {key:'role-permissions',label:'角色权限'},
] as const;
export type AccessTab=typeof accessTabs[number]['key'];
type Role='owner'|'contributor'|'viewer';
type ViewerLevel='read'|'none';
type ViewerPermissions={modeling:ViewerLevel;knowledge:ViewerLevel};
type Member={id:string;name:string;email:string;role:string;permission?:Role;locked?:boolean};
type Group={id:string;name:string;members:string[];permission?:Role};
type Snapshot={
  members:Member[];groups:Group[];available_members:Member[];available_groups:Group[];
  can_manage:boolean;viewer_permissions:ViewerPermissions;
};
const roleNames:Record<Role,string>={owner:'所有者',contributor:'协作者',viewer:'查看者'};
const roles=Object.entries(roleNames).map(([value,label])=>({value,label}));
const levels=[{value:'read',label:'只读'},{value:'none',label:'无权限'}];
const match=(value:string,search:string)=>value.toLowerCase().includes(search.toLowerCase().trim());
type GrantTab='members'|'groups';

export function searchable<T>(key:'name'|'email',label:string){
  return {
    filterIcon:<SearchOutlined aria-label={'搜索'+label}/>,
    filterDropdown:({selectedKeys,setSelectedKeys,confirm,clearFilters}:any)=><Space direction="vertical" style={{padding:10}}>
      <Input aria-label={'搜索'+label} placeholder={'搜索'+label} value={selectedKeys[0]||''}
        onChange={event=>setSelectedKeys(event.target.value?[event.target.value]:[])}
        onPressEnter={()=>confirm()}/>
      <Space><Button type="primary" onClick={()=>confirm()}>搜索</Button>
        <Button onClick={()=>{clearFilters?.();confirm();}}>重置</Button></Space>
    </Space>,
    onFilter:(value,record:T)=>match(String(record[key]||''),String(value)),
    sorter:(a:T,b:T)=>String(a[key]||'').localeCompare(String(b[key]||'')),
  };
}

export default function ProjectAccessSettings({projectId,accountId,tab,onTabChange,reload,openGroups}:{
  openGroups?:()=>void;projectId:string;accountId:string;tab:AccessTab;onTabChange:(value:AccessTab)=>void;reload:()=>Promise<void>;
}){
  const [data,setData]=useState<Snapshot>();
  const [loadError,setLoadError]=useState('');
  const [busy,setBusy]=useState(false);
  const [adding,setAdding]=useState<GrantTab>();
  const [target,setTarget]=useState<string>();
  const [role,setRole]=useState<Role>('viewer');
  const [viewer,setViewer]=useState<ViewerPermissions>();
  const base='/projects/'+projectId+'/access-control';

  useEffect(()=>{
    let active=true;
    api(base).then(result=>{if(active)setData(result);})
      .catch(error=>{if(active)setLoadError(error.message);});
    return ()=>{active=false;};
  },[base]);

  async function save(path:string,body:unknown){
    setBusy(true);
    try{
      setData(await api(base+path,'PUT',body));
      setAdding(undefined);setViewer(undefined);
      message.success('已保存');
      await reload();
    }catch(error){message.error(error.message);throw error;}
    finally{setBusy(false);}
  }

  function permission(subject:GrantTab,row:Member|Group,locked=false){
    return <Space>
      <Select aria-label={row.name+'的权限'} value={row.permission} options={roles} style={{minWidth:108}}
        disabled={!data?.can_manage||locked||busy}
        onChange={value=>{void save('/'+subject+'/'+row.id,{permission:value}).catch(()=>{});}}/>
      {data?.can_manage&&!locked&&<Button type="link" disabled={busy}
        aria-label={'移除'+row.name} onClick={()=>Modal.confirm({
          title:'移除'+row.name+'的项目授权？',okText:'移除',cancelText:'取消',
          onOk:()=>save('/'+subject+'/'+row.id,{permission:null}),
        })}>移除</Button>}
    </Space>;
  }

  const activeAdd=tab==='groups'?'添加群组':'添加成员';
  const candidates=adding==='groups'?data?.available_groups:data?.available_members;
  const viewerDescription=[['建模',data?.viewer_permissions.modeling],['知识库',data?.viewer_permissions.knowledge]];
  if(loadError)return <Alert type="error" message={loadError}/>;

  return <>
    <Tabs className="project-access-tabs" activeKey={tab} onChange={key=>onTabChange(key as AccessTab)}
      tabBarExtraContent={data?.can_manage&&tab!=='role-permissions'?<Button type="primary" onClick={()=>{
        setTarget(undefined);setRole('viewer');setAdding(tab);
      }}>{activeAdd}</Button>:undefined}
      items={[
        {key:'members',label:'管理成员',children:<Table<Member> loading={!data} rowKey="id" dataSource={data?.members}
          scroll={{x:580}} columns={[
            {title:'名称',dataIndex:'name',...searchable<Member>('name','名称'),render:(value,row)=><Space>
              <span className="organization-avatar" aria-hidden="true">{Array.from(row.name)[0]?.toUpperCase()}</span>
              {value}{row.id===accountId&&<span className="muted">你</span>}
            </Space>},
            {title:'邮箱',dataIndex:'email',...searchable<Member>('email','邮箱'),render:value=>value||'—'},
            {title:'组织角色',dataIndex:'role',defaultSortOrder:'ascend',sorter:(a,b)=>a.role.localeCompare(b.role),
              render:value=>value==='admin'?<Tag className="wren-role">管理员</Tag>:<Tag>成员</Tag>},
            {title:'权限',render:(_,row)=>permission('members',row,row.locked)},
          ]}/>},
        {key:'groups',label:'管理群组',children:<Table<Group> loading={!data} rowKey="id" dataSource={data?.groups}
          scroll={{x:450}} columns={[
            {title:'名称',dataIndex:'name',...searchable<Group>('name','名称')},
            {title:'成员',render:(_,row)=>row.members.length},
            {title:'权限',render:(_,row)=>permission('groups',row)},
          ]} locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={<><div>此项目尚无群组。</div><p>群组需先在组织中创建，再添加到这里。</p></>}/>}}/>},
        {key:'role-permissions',label:'角色权限',children:<Table rowKey="role" pagination={false}
          dataSource={[
            {role:'owner' as Role,description:['完整访问权限']},
            {role:'contributor' as Role,description:['建模：读取与更新','知识库：创建、读取、更新、删除']},
            {role:'viewer' as Role,description:viewerDescription.map(([name,level])=>name+'：'+(level==='none'?'无权限':'只读'))},
          ]} columns={[
            {title:'角色',dataIndex:'role',render:value=>roleNames[value]},
            {title:'描述',dataIndex:'description',render:values=><ul>{values.map(value=><li key={value}>{value}</li>)}</ul>},
            {title:'',render:(_,row)=>row.role==='viewer'&&data?.can_manage&&
              <Button type="link" onClick={()=>setViewer({...data.viewer_permissions})}>更改权限</Button>},
          ]}/>},
      ]}/>
    <Modal centered width={460} title={adding==='groups'?'添加群组':'添加成员'} open={Boolean(adding)} confirmLoading={busy}
      onCancel={()=>setAdding(undefined)} cancelText="取消" okText="新增" okButtonProps={{disabled:!target}}
      onOk={()=>{if(adding&&target)void save('/'+adding+'/'+target,{permission:role}).catch(()=>{});}}>
      <Space direction="vertical" style={{display:'flex'}}>
        <label>{adding==='groups'?'群组':'成员'}*</label>
        <Select aria-label={adding==='groups'?'组织群组':'组织成员'} style={{width:'100%'}} showSearch value={target}
          placeholder={adding==='groups'?'选择组织群组':'选择组织成员'} optionFilterProp="label" onChange={setTarget}
          options={candidates?.map(row=>({value:row.id,label:'email' in row&&row.email?row.name+' · '+row.email:row.name}))}/>
        {adding==='groups'&&!candidates?.length&&<p>目前还没有群组。{openGroups&&<>到 <Button type="link" onClick={()=>{setAdding(undefined);openGroups();}}>成员 › 群组</Button> 创建</>}</p>}
        <label>权限</label>
        <Select aria-label="项目权限" value={role} options={roles} onChange={setRole} style={{width:'100%'}}/>
        {adding==='members'&&<p>请先将成员添加到组织，再添加到项目。</p>}
      </Space>
    </Modal>
    <Modal centered title="查看者权限" open={Boolean(viewer)} confirmLoading={busy} onCancel={()=>setViewer(undefined)}
      cancelText="取消" okText="保存" onOk={()=>{if(viewer)void save('/viewer-permissions',viewer).catch(()=>{});}}>
      {viewer&&(['modeling','knowledge'] as const).map(module=>{
        const model=module==='modeling';
        return <section className="viewer-grant" key={module}>
          <h3>{model?'建模':'知识'}</h3>
          <p>{model?'定义数据模型、关系与计算，帮助 AI 理解数据结构与业务逻辑':'保存并管理经过验证的信息，帮助 AI 生成更准确且一致的回复'}</p>
          <Radio.Group aria-label={(model?'建模':'知识')+'权限'} value={viewer[module]}
            onChange={e=>setViewer({...viewer,[module]:e.target.value})}>
            {levels.map(({value,label})=><Radio key={value} value={value}>{label}
              <small>{value==='none'?'该模块将不会显示在用户界面中。':model?'可查看模型结构与关系，但无法进行更改。':'可浏览现有的问题与 SQL 配对及行为指引，但无法添加或编辑。'}</small>
            </Radio>)}
          </Radio.Group>
        </section>;
      })}
    </Modal>
  </>;
}
