import {useEffect,useState} from 'react';
import {Alert,Button,Empty,Modal,Spin} from 'antd';
import {api} from './api';

export default function AgentMemorySettings({projectId}:{projectId:string}){
  const endpoint='/settings/agent/memories?project_id='+encodeURIComponent(projectId);
  const [content,setContent]=useState<string>();
  const [error,setError]=useState('');
  const [confirm,setConfirm]=useState(false);
  const [resetting,setResetting]=useState(false);
  const [resetError,setResetError]=useState('');

  useEffect(()=>{
    let active=true;
    api(endpoint).then(result=>{if(active)setContent(result.content);})
      .catch(error=>{if(active)setError(error.message);});
    return ()=>{active=false;};
  },[endpoint]);

  async function reset(){
    if(resetting)return;
    setResetting(true);
    setResetError('');
    try{
      const result=await api(endpoint,'DELETE');
      setContent(result.content);
      setConfirm(false);
    }catch(error){
      setResetError(error.message);
    }finally{
      setResetting(false);
    }
  }

  return <>
    <div className="agent-memory-heading">
      <h1>记忆</h1>
      {content&&<Button danger onClick={()=>{setResetError('');setConfirm(true);}}>重置记忆</Button>}
    </div>
    <p className="agent-memory-description">个性化记忆会在每个项目中为你私密保存。智能体会按用户自动管理这些记忆以确保上下文准确，你可以在此查看或重置。</p>
    {error?<Alert showIcon type="error" message={error}/>:content===undefined?
      <div className="agent-memory-loading"><Spin/></div>:content?
      <section className="agent-memory-document" aria-label="只读记忆文件">
        <h2>MEMORY.md</h2>
        <pre aria-label="记忆内容" tabIndex={0}>{content.split('\n').map((line,index)=>
          <span className="agent-memory-line" key={index}>
            <span className="agent-memory-line-number" aria-hidden="true">{index+1}</span>
            <span>{line || ' '}</span>{'\n'}
          </span>)}</pre>
      </section>:<div className="agent-memory-empty"><Empty description="暂无记忆"/></div>}
    <Modal title="重置记忆" open={confirm} centered onCancel={()=>setConfirm(false)} onOk={reset}
      okText="重置记忆" cancelText="取消" okButtonProps={{danger:true}} confirmLoading={resetting}
      cancelButtonProps={{disabled:resetting}} closable={!resetting} keyboard={!resetting} maskClosable={!resetting}>
      <p>此操作会清除你在当前项目中的记忆，且无法撤销。</p>
      {resetError&&<Alert showIcon type="error" message={resetError}/>}
    </Modal>
  </>;
}
