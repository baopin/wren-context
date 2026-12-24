import {writeClipboard} from './browserSupport';
import {useState} from 'react';
import {Alert,Button,Descriptions,Select,Space,message} from 'antd';
import {api} from './api';

export function ProjectApi({project}:{project:any}){
  const base='/projects/'+project.id;
  const release=project.active_release_id;
  const endpoints=[
    {value:base+'/health',label:'项目连接与模型状态'},
    {value:base+'/lifecycle/releases',label:'发布版本列表'},
    ...(release&&project.access?.modeling!==false?[{value:base+'/lifecycle/releases/'+release+'/completions',label:'当前发布的模型、视图与字段'}]:[]),
  ];
  const [selection,setSelection]=useState<string>();
  const [loading,setLoading]=useState(false);
  const [response,setResponse]=useState<{path:string;body:unknown;error:boolean}>();
  const endpoint=endpoints.find(item=>item.value===selection)?.value||endpoints[0].value;
  return <section className="context-detail" aria-label="项目 API">
    <p>在当前登录会话中测试只读接口。访问权限与项目权限一致。</p>
    <Space wrap>
      <Select aria-label="选择 API 接口" value={endpoint} options={endpoints} onChange={setSelection}/>
      <Button type="primary" loading={loading} onClick={async()=>{
        setLoading(true);
        try{setResponse({path:endpoint,body:await api(endpoint),error:false})}
        catch(e){setResponse({path:endpoint,body:e.message,error:true})}
        finally{setLoading(false);}
      }}>发送 GET 请求</Button>
      <Button onClick={async()=>{
        try{await writeClipboard(location.origin+'/api'+endpoint);message.success('已复制请求地址')}
        catch{message.error('复制失败，可以选中下方地址手动复制');}
      }}>复制地址</Button>
    </Space>
    <p className="context-api-path"><code>GET /api{endpoint}</code></p>
    {response?.path===endpoint&&(response.error
      ? <Alert showIcon type="error" message={String(response.body)}/>
      : <pre className="context-api-response" aria-label="API 响应">{JSON.stringify(response.body,null,2)}</pre>)}
  </section>;
}

export function ProjectSecurity({project,admin,onNavigate}:{
  project:any;admin:boolean;onNavigate:(page:string,tab?:string)=>void;
}){
  return <section className="context-detail" aria-label="项目数据安全">
    <Descriptions size="small" column={1} bordered>
      <Descriptions.Item label="项目访问">管理员与已授权项目成员</Descriptions.Item>
      <Descriptions.Item label="当前角色">{admin?'管理员':'分析员'}</Descriptions.Item>
      {admin&&<Descriptions.Item label="已分配成员">{project.members?.length||0} 人</Descriptions.Item>}
      <Descriptions.Item label="查询约束">仅对发布版本执行只读查询，应用查询超时、并发和结果限制。</Descriptions.Item>
      <Descriptions.Item label="数据权限范围">以项目授权和数据源账户权限为准。应用目前按项目授权。</Descriptions.Item>
    </Descriptions>
    {admin&&<Space wrap>
      <Button type="primary" onClick={()=>onNavigate('settings','users')}>管理项目成员</Button>
      <Button onClick={()=>onNavigate('settings','budgets')}>配置执行预算</Button>
      <Button onClick={()=>onNavigate('settings','audit')}>查看审计</Button>
    </Space>}
  </section>;
}
