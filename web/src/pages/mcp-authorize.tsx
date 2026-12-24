import {useEffect,useState} from 'react';
import {Alert,Button,Form,Input,Select,Space,Spin} from 'antd';
import {api,setCSRF} from '@/components/context/api';

type RequestInfo={client_name:string;redirect_host:string;organizations:{id:string;name:string}[]};

export default function McpAuthorize(){
  const [request,setRequest]=useState<RequestInfo>();
  const [loading,setLoading]=useState(true);
  const [login,setLogin]=useState(false);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [organization,setOrganization]=useState<string>();

  async function load(){
    const actor=await api('/auth/me');
    setCSRF(actor.csrf);
    const info=await api('/mcp-oauth/request'+location.search);
    setRequest(info);
    if(info.organizations.length===1)setOrganization(info.organizations[0].id);
  }

  useEffect(()=>{
    load().catch(error=>{if(error.status===401)setLogin(true);else setError(error.message);})
      .finally(()=>setLoading(false));
  },[]);

  async function submit(){
    if(!organization||busy)return;
    setBusy(true);setError('');
    try{
      const params=Object.fromEntries(new URLSearchParams(location.search));
      const result=await api('/mcp-oauth/authorize','POST',{...params,organization_id:organization});
      location.assign(result.redirect);
    }catch(error){setError(error.message);setBusy(false);}
  }

  return <main className="login">
    <h1>授权 MCP 连接</h1>
    {error&&<Alert type="error" showIcon message={error}/>}
    {loading?<Spin/>:login?<Form layout="vertical" onFinish={async values=>{
      if(busy)return;
      setBusy(true);setError('');
      try{
        await api('/auth/login','POST',values);
        setLogin(false);
        await load();
      }catch(error){setError(error.message);}
      finally{setBusy(false);}
    }}>
      <Form.Item name="name" label="用户名" rules={[{required:true}]}><Input autoComplete="username"/></Form.Item>
      <Form.Item name="password" label="密码" rules={[{required:true}]}><Input.Password autoComplete="current-password"/></Form.Item>
      <Button type="primary" htmlType="submit" loading={busy}>登录</Button>
    </Form>:request&&<>
      <p><strong>{request.client_name}</strong> 请求访问 Wren Context。请选择要连接的组织。</p>
      <p>授权后返回 <code>{request.redirect_host}</code>。</p>
      {request.organizations.length?<Space direction="vertical" style={{display:'flex'}}>
        <Select aria-label="选择组织" options={request.organizations.map(item=>({label:item.name,value:item.id}))}
          value={organization} onChange={setOrganization} style={{width:'100%'}}/>
        <Button type="primary" disabled={!organization} loading={busy} onClick={submit}>授权连接</Button>
      </Space>:<Alert type="info" message="当前账号没有可连接的 MCP 组织。"/>}
    </>}
  </main>;
}
