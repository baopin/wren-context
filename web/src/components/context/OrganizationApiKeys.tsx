import {writeClipboard} from './browserSupport';
import {useEffect,useState} from 'react';
import {Alert,Button,Empty,Form,Input,Modal,Table,message} from 'antd';
import {CopyOutlined} from '@ant-design/icons';
import moment from 'moment';
import {api} from './api';

type ApiKey={id:string;name:string;masked_key:string;created_at:number;last_used_at:number|null;creator:string};
const stamp=(at:number|null)=>at==null?'—':moment.unix(at).format('YYYY-MM-DD HH:mm:ss');

export default function ApiKeys({scope,workspace,projectNumber}:{
  scope:'项目'|'组织';workspace:{id:string;public_id:string;name:string};projectNumber:string;
}){
  const organization=scope==='组织';
  const title=scope+' API 密钥';
  const description=organization
    ? '可访问本组织内的多个项目、创建项目并修改部分项目设置。仅接入一个项目时，请使用项目 API 密钥。'
    : '仅可在此项目中发起问答、提交查询和查看结果，不能创建项目或修改项目设置。';
  const root=(organization?'/organizations/':'/projects/')+encodeURIComponent(workspace.id)+'/api-keys';
  const [keys,setKeys]=useState<ApiKey[]>();
  const [error,setError]=useState('');
  const [name,setName]=useState('');
  const [creating,setCreating]=useState(false);
  const [showNew,setShowNew]=useState(false);
  const [secret,setSecret]=useState<string>();
  useEffect(()=>{
    let active=true;
    api(root).then(items=>{if(active)setKeys(items);})
      .catch(error=>{if(active)setError(error.message);});
    return ()=>{active=false;};
  },[root]);

  async function create(){
    if(!name.trim()||creating)return;
    setCreating(true);
    try{
      const {key,...record}=await api(root,'POST',{name:name.trim()});
      setKeys(current=>[record,...(current||[])]);
      setSecret(key);
      setShowNew(false);
    }catch(error){message.error(error.message);}
    finally{setCreating(false);}
  }

  function revoke(row:ApiKey){
    Modal.confirm({title:'撤销'+title+'？',content:<>撤销后，使用「{workspace.name}」中密钥「{row.name}」的应用将无法继续调用。</>,okText:'撤销',cancelText:'取消',
      okButtonProps:{danger:true},onOk:async()=>{
        try{
          await api(root+'/'+encodeURIComponent(row.id),'DELETE');
          setKeys(current=>current?.filter(key=>key.id!==row.id));
        }catch(error){message.error(error.message);throw error;}
      }});
  }

  const identity=<div className="api-identity">
    <strong>{workspace.name}</strong>
    <span>{scope} ID <code>{workspace.public_id}</code>
      <Button type="text" size="small" icon={<CopyOutlined/>} aria-label={'复制'+scope+' ID'} onClick={async()=>{
        try{await writeClipboard(workspace.public_id);message.success('已复制');}
        catch{message.error('无法访问剪贴板');}
      }}/>
    </span>
  </div>;
  return <div className="api-keys">
    <div className="api-management-heading">
      <h1>{title}</h1>
      <Button type="primary" disabled={!keys} onClick={()=>{setName('');setShowNew(true);}}>新建{title}</Button>
    </div>
    {identity}
    <p>{description} <a href={'/projects/'+projectNumber+'/api-management/docs'}>查看接口文档</a></p>
    {error?<Alert showIcon type="error" message={error}/>:<Table<ApiKey> rowKey="id" loading={!keys} dataSource={keys}
      className="api-management-table" size="small" scroll={{x:804}} pagination={keys&&keys.length>10?{pageSize:10}:false}
      columns={[
        {title:'名称',dataIndex:'name',width:136,ellipsis:true},
        {title:'密钥',dataIndex:'masked_key',width:155,render:value=><code>{value}</code>},
        {title:'创建时间',dataIndex:'created_at',width:165,render:stamp},
        {title:'最后使用时间',dataIndex:'last_used_at',width:165,render:stamp},
        {title:'创建者',dataIndex:'creator',width:108,ellipsis:true},
        {title:'操作',width:75,render:(_,row)=>
          <Button type="link" danger size="small" aria-label={'撤销 '+row.name} onClick={()=>revoke(row)}>撤销</Button>},
      ]} locale={{emptyText:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={'暂无'+title}/>}}/>}
    <Modal title={'新建'+title} open={showNew} onCancel={()=>setShowNew(false)} onOk={create}
      width={440} centered confirmLoading={creating} closable={!creating} maskClosable={!creating} keyboard={!creating}
      cancelText="取消" okText="新建" cancelButtonProps={{disabled:creating}} okButtonProps={{disabled:!name.trim()}}>
      {identity}
      <p>{description}</p>
      <Form layout="vertical" onFinish={create}>
        <Form.Item label={title+'名称'} htmlFor="organization-key-name">
          <Input id="organization-key-name" placeholder={'输入'+title+'名称'} value={name} maxLength={80}
            disabled={creating} onChange={event=>setName(event.target.value)} autoFocus/>
        </Form.Item>
      </Form>
    </Modal>
    {secret&&<Modal title={title+'已创建'} open centered footer={<Button type="primary" onClick={()=>setSecret(undefined)}>关闭</Button>}
      onCancel={()=>setSecret(undefined)} maskClosable={false}>
      {identity}
      <p>请保存此密钥。完整密钥仅在创建后显示一次。</p>
      <Input aria-label="完整 API 密钥" readOnly value={secret} suffix={<Button type="text" size="small"
        icon={<CopyOutlined/>} aria-label="复制 API 密钥" onClick={async()=>{
          try{await writeClipboard(secret);message.success('已复制');}
          catch{message.error('无法访问剪贴板');}
        }}/>}/>
    </Modal>}
  </div>;
}
