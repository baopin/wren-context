import {writeClipboard} from './browserSupport';
import {useEffect,useState} from 'react';
import {Alert,Button,Form,Input,Modal,Select,Space,Table,Tabs,message} from 'antd';
import {ArrowDownOutlined,ArrowUpOutlined,CopyOutlined,SwapOutlined} from '@ant-design/icons';
import {api} from './api';
import OrganizationGroups,{type Group} from './OrganizationGroups';
import {searchable} from './ProjectAccessSettings';

export type OrganizationTab='members'|'groups';
type Role='admin'|'member';
type Member={id:string;name:string;display_name:string;email:string;organization_role:Role;locked:boolean};
type Directory={members:Member[];groups:Group[];projects:{id:string;name:string}[]};
type Grant='owner'|'contributor'|'viewer';
const projectRoles=[{value:'owner',label:'所有者'},{value:'contributor',label:'协作者'},{value:'viewer',label:'查看者'}];
const roles=[{value:'admin',label:'管理员'},{value:'member',label:'成员'}];
const sortableTitle=(label:string,key:string)=>({sortColumn,sortOrder})=>{
  const order=sortColumn?.dataIndex===key?sortOrder:undefined;
  return <span className="organization-member-sort-label">{label}{
    order==='ascend'?<ArrowUpOutlined aria-hidden="true" className="active"/>:
    order==='descend'?<ArrowDownOutlined aria-hidden="true" className="active"/>:
    <SwapOutlined aria-hidden="true" rotate={90}/>
  }</span>;
};


export default function OrganizationMembers({organizationId,accountId,tab,onTabChange}:{
  organizationId:string;accountId:string;tab:OrganizationTab;onTabChange:(tab:OrganizationTab)=>void;
}){
  const [data,setData]=useState<Directory>();
  const [error,setError]=useState('');
  const [roleSaving,setRoleSaving]=useState<string>();
  const [createGroup,setCreateGroup]=useState(false);
  const [inviteOpen,setInviteOpen]=useState(false);
  const [inviteSaving,setInviteSaving]=useState(false);
  const [inviteLink,setInviteLink]=useState('');
  const [inviteForm]=Form.useForm<{email:string;role:Role}>();
  const [grants,setGrants]=useState<Record<string,Grant>>({});
  const [selection,setSelection]=useState<string[]>([]);
  const inviteRole=Form.useWatch('role',inviteForm);
  const selected=inviteRole==='admin'?(data?.projects||[]).map(p=>p.id):selection;
  const root='/organizations/'+encodeURIComponent(organizationId);
  useEffect(()=>{
    let active=true;
    api(root+'/groups').then(value=>{if(active)setData(value);})
      .catch(error=>{if(active)setError(error.message);});
    return ()=>{active=false;};
  },[root]);

  async function changeRole(id:string,role:Role){
    setRoleSaving(id);
    try{
      const member=await api(root+'/members/'+id,'PATCH',{role});
      setData(current=>current&&({...current,members:current.members.map(item=>item.id===id?member:item)}));
      message.success('角色已更新');
    }catch(error){message.error(error.message);}
    finally{setRoleSaving(undefined);}
  }

  const members=data?.members.map(item=>({...item,name:item.display_name||item.name}));
  if(error)return <Alert showIcon type="error" message={error}/>;
  return <>
    <Tabs className="organization-members-tabs" activeKey={tab} onChange={key=>onTabChange(key as OrganizationTab)}
      tabBarExtraContent={<Button type="primary" disabled={!data} onClick={()=>{
        if(tab==='groups'){setCreateGroup(true);return;}
        inviteForm.resetFields();setGrants({});setSelection([]);setInviteLink('');setInviteOpen(true);
      }}>{tab==='groups'?'创建群组':'邀请成员'}</Button>}
      items={[
        {key:'members',label:'组织成员',children:<>
          <h2>成员（{data?.members.length??0}）</h2>
          <Table<Member> rowKey="id" size="small" loading={!data} dataSource={members}
            scroll={{x:525}} pagination={members&&members.length>20?{pageSize:20}:false}
            columns={[
              {title:sortableTitle('名称','name'),dataIndex:'name',width:'32%',...searchable<Member>('name','名称'),render:(name,member)=><Space>
                <span aria-hidden="true" className="organization-member-avatar">{Array.from(name as string)[0]?.toUpperCase()}</span>
                {name}{member.id===accountId&&<span className="muted">你</span>}
              </Space>},
              {title:sortableTitle('邮箱','email'),dataIndex:'email',width:'32%',...searchable<Member>('email','邮箱'),render:email=>email||'—'},
              {title:sortableTitle('角色','organization_role'),dataIndex:'organization_role',defaultSortOrder:'ascend',
                sorter:(a,b)=>a.organization_role.localeCompare(b.organization_role),render:(role,member)=>
                  <Select aria-label={member.name+'的角色'} options={roles} value={role} disabled={member.locked||member.id===accountId||Boolean(roleSaving)}
                    loading={roleSaving===member.id} onChange={value=>void changeRole(member.id,value)}/>},
            ]}/>
        </>},
        {key:'groups',label:'群组',children:<OrganizationGroups groups={data?.groups} members={members}
          open={createGroup} onClose={()=>setCreateGroup(false)}
          onCreate={async values=>{
            const group=await api(root+'/groups','POST',values);
            setData(current=>current&&({...current,groups:[...current.groups,group]}));
          }}/>},
      ]}/>
    <Modal centered width={540} title="邀请成员" open={inviteOpen} onCancel={()=>setInviteOpen(false)} closable={!inviteSaving}
      maskClosable={!inviteSaving} keyboard={!inviteSaving} cancelButtonProps={{disabled:inviteSaving}}
      confirmLoading={inviteSaving} onOk={()=>inviteLink?setInviteOpen(false):inviteForm.submit()}
      okText={inviteLink?'完成':'生成邀请链接'} cancelText="取消">
      {inviteLink?<Form layout="vertical">
        <Form.Item label="邀请链接"><Input aria-label="邀请链接" value={inviteLink} readOnly suffix={
          <Button type="text" size="small" icon={<CopyOutlined/>} aria-label="复制邀请链接" onClick={async()=>{
            try{await writeClipboard(inviteLink);message.success('已复制');}
            catch{message.error('无法访问剪贴板');}
          }}/>}/></Form.Item>
        <p>请将链接发给受邀者。链接 7 天内有效，只能使用一次。</p>
      </Form>:<Form form={inviteForm} initialValues={{role:"member"}} layout="vertical" onFinish={async values=>{
        if(inviteSaving)return;
        setInviteSaving(true);
        try{
          const permissions=Object.fromEntries(selected.map(id=>[id,values.role==='admin'?'owner':grants[id]||'viewer']));
          const result=await api(root+'/invitations','POST',{...values,grants:permissions});
          setInviteLink(window.location.origin+'/organization-invite#'+result.token);
        }catch(error){message.error(error.message);}
        finally{setInviteSaving(false);}
      }}>
        <Form.Item name="email" label="邮箱" rules={[{required:true,type:'email',message:'请输入有效的邮箱地址'}]}>
          <Input type="email" autoComplete="off" maxLength={80}/>
        </Form.Item>
        <Form.Item name="role" label="组织角色" rules={[{required:true}]}>
          <Select aria-label="组织角色" options={roles}/>
        </Form.Item>
        <div className="invite-project-selection">
          <strong>选择项目</strong>
          <p>已选 {selected.length} 个，共 {data?.projects?.length||0} 个项目</p>
          <Table size="small" rowKey="id" pagination={false} scroll={{y:205}} dataSource={data?.projects}
            rowSelection={{selectedRowKeys:selected,onChange:keys=>setSelection(keys.map(String)),
              getCheckboxProps:()=>({disabled:inviteRole==='admin'})}}
            columns={[
              {title:'项目名称',dataIndex:'name'},
              {title:'权限',render:(_,project)=><Select style={{minWidth:115}} options={projectRoles}
                aria-label={project.name+'的项目权限'} value={inviteRole==='admin'?'owner':grants[project.id]||'viewer'}
                disabled={inviteRole==='admin'||!selection.includes(project.id)}
                onChange={value=>setGrants(prev=>({...prev,[project.id]:value as Grant}))}/>},
            ]}/>
        </div>
      </Form>}
    </Modal>
  </>;
}
