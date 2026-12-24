import {writeClipboard} from './browserSupport';
import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Input,Radio,Select,message} from 'antd';
import {CopyOutlined} from '@ant-design/icons';
import type {ApiManagementTab} from './ApiManagement';
import type {NavigationProject} from './WorkspaceNavigation';

type ToolTab=Exclude<ApiManagementTab,'history'|'keys'>;
const titles={docs:'接口文档',examples:'调用示例',debug:'在线调试'};

function Debug({projectPath}:{projectPath:string}){
  const endpoints=[
    {value:projectPath+'/health',label:'项目健康状态'},
    {value:projectPath+'/lifecycle/releases',label:'项目发布记录'},
  ];
  const [path,setPath]=useState(endpoints[0].value);
  const [token,setToken]=useState('');
  const [busy,setBusy]=useState(false);
  const [output,setOutput]=useState('');
  const controller=useRef<AbortController>();
  useEffect(()=>()=>controller.current?.abort(),[]);

  async function send(){
    if(!token.trim()||busy||!endpoints.some(item=>item.value===path))return;
    const abort=new AbortController();
    controller.current=abort;
    const timer=setTimeout(()=>abort.abort(),12000);
    setBusy(true);setOutput('');setToken('');
    const started=performance.now();
    try{
      const response=await fetch(path,{
        method:'GET',credentials:'omit',redirect:'error',cache:'no-store',
        headers:{Authorization:'Bearer '+token.trim()},signal:abort.signal,
      });
      const data=await response.json();
      const body=JSON.stringify(data,null,2).replaceAll(token.trim(),'***');
      setOutput('HTTP '+response.status+' · '+Math.round(performance.now()-started)+' ms\n'+
        (body.length>24000?body.slice(0,24000)+'\n… 已截断显示':body));
    }catch{
      setOutput(abort.signal.aborted?'请求已超时。':'无法读取响应，请检查连接和密钥格式。');
    }finally{
      clearTimeout(timer);setBusy(false);
    }
  }
  return <>
    <p>只向当前站点发送 GET 请求。密钥在发送后清空，成功调用会更新最后使用时间和调用历史。</p>
    <div className="api-controls">
      <Select aria-label="调试接口" options={endpoints} value={path} disabled={busy}
        onChange={value=>{setPath(value);setOutput('');}}/>
    </div>
    <pre>GET {path}</pre>
    <div className="api-controls">
      <Input.Password autoComplete="off" aria-label="调试密钥" placeholder="粘贴完整 API 密钥，无需填写 Bearer"
        value={token} disabled={busy} onChange={e=>setToken(e.target.value)} onPressEnter={send}/>
      <Button type="primary" disabled={!token.trim()} loading={busy} onClick={send}>发送请求</Button>
    </div>
    {output&&<><h2>响应</h2><pre aria-live="polite">{output}</pre></>}
  </>;
}

function Examples({projectPath,number}:{projectPath:string;number:string}){
  const [language,setLanguage]=useState('curl');
  const [ask,setAsk]=useState(false);
  const endpoint=ask?'/api/runs':projectPath+'/health';
  const payload=JSON.stringify({project_id:number,mode:'ask',question:'当前项目有哪些可用的数据表？'});
  const code=language==='curl'
    ? 'curl -sS -H "Authorization: Bearer $WREN_API_KEY" '+(ask?"-H 'Content-Type: application/json' -d '"+payload+"' ":'')+'"'+location.origin+endpoint+'"'
    : ['import os, requests','url = "'+location.origin+endpoint+'"',
       'headers = {"Authorization": "Bearer " + os.environ["WREN_API_KEY"]}',
       'r = requests.'+(ask?'post':'get')+'(url, headers=headers'+(ask?', json='+payload:'')+', timeout=15)',
       'r.raise_for_status()', 'print(r.json())',
       ...(ask?['# 使用同一密钥查询任务进度','result = requests.get(url + "/" + r.json()["id"], headers=headers, timeout=15)','result.raise_for_status()','print(result.json())']:[])].join('\n');
  return <>
    <p>请先在本机设置环境变量 <code>WREN_API_KEY</code>。示例使用当前站点地址，在其他服务器运行时请换成该服务器可访问的地址。</p>
    <div className="api-controls">
      <Radio.Group value={language} onChange={e=>setLanguage(e.target.value)}>
        <Radio.Button value="curl">cURL · Bash</Radio.Button><Radio.Button value="py">Python</Radio.Button>
      </Radio.Group>
      <Select aria-label="示例接口" value={ask?'ask':'health'} onChange={value=>setAsk(value==='ask')}
        options={[{value:'health',label:'查看项目健康状态'},{value:'ask',label:'提交自然语言问题'}]}/>
    </div>
    {ask&&<Alert type="info" showIcon message="运行示例会创建问答任务并可能产生模型费用。请先发布项目，再用返回的 id 查询任务状态。"/>}
    <pre>{code}</pre>
    <Button icon={<CopyOutlined/>} onClick={async()=>{
      try{await writeClipboard(code);message.success('已复制');}
      catch{message.error('无法访问剪贴板');}
    }}>复制代码</Button>
  </>;
}

export default function ApiTools({tab,workspace,onChange}:{
  tab:ToolTab;workspace:NavigationProject;onChange:(tab:ApiManagementTab)=>void;
}){
  const path='/api/projects/'+workspace.public_id;
  const rows=[
    ['GET /api/projects','列出密钥可访问的项目'],
    ['GET '+path,'查看当前项目详情'],
    ['GET '+path+'/health','查看项目健康状态'],
    ['GET '+path+'/lifecycle/releases','列出已发布版本'],
    ['POST /api/v2/run_sql','只读查询。提交 projectId（五位项目 ID）和 sql，返回 records、columns、totalRows 和 truncated。超过 12 秒返回 202，请按 id 查询进度，勿重复提交。'],
    ['POST /api/runs','提交任务。传入 project_id、mode 和 question（ask）或 sql（query）'],
    ['GET /api/runs/{id}','使用提交任务的密钥查询状态和结果'],
    ['POST /api/projects','仅组织密钥可用。传入 name，在所属组织中创建项目'],
    ['PATCH '+path,'仅组织密钥可用。修改名称、时区等设置，不可管理成员或归档'],
  ];
  return <div className="api-tools">
    <h1>{titles[tab]}</h1>
    <div className="api-identity"><strong>{workspace.name}</strong><span>项目 ID {workspace.public_id}</span></div>
    {tab==='debug'?<Debug projectPath={path}/>:tab==='examples'
      ? <Examples projectPath={path} number={workspace.public_id}/>
      : <>
        <p>接入当前项目时使用项目 API 密钥。跨项目调用或创建项目时，在「设置 → 组织」申请组织 API 密钥。</p>
        <pre>{location.origin+'\nAuthorization: Bearer <API 密钥>'}</pre>
        <div className="api-controls"><Button type="primary" onClick={()=>onChange('debug')}>在线调试</Button>
          <Button onClick={()=>onChange('examples')}>调用示例</Button></div>
        <h2>常用接口</h2>
        {rows.map(([route,description])=><div key={route} className="api-doc-row"><code>{route}</code><span>{description}</span></div>)}
        <h2>常见错误</h2>
        <p>401 请检查密钥是否正确或已撤销。403 请检查操作权限。404 请核对项目 ID 和权限范围。409 请查看响应中的原因并确认项目已发布。</p>
      </>}
  </div>;
}
