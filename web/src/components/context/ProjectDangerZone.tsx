import WorkspaceAction from './WorkspaceAction';
import {useRef,useState} from 'react';
import {Alert,Button,Modal,message} from 'antd';
import {api} from './api';
import type {MetadataProject} from './SettingsMetadata';

export default function ProjectDangerZone({project,reload,onReset}:{project:MetadataProject;reload:()=>Promise<void>;onReset:()=>void}){
  const [target,setTarget]=useState<{id:string;name:string;resetId?:string;requestId:string}>();
  const pending=useRef(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  function open(){
    setError('');
    setTarget({
      id:project.id,name:project.name,resetId:project.last_reset_id,
      requestId:Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join(''),
    });
  }
  async function reset(){
    if(pending.current||!target||target.id!==project.id)return;
    pending.current=true;
    setBusy(true);
    setError('');
    try{
      await api('/projects/'+target.id+'/reset','POST',{
        request_id:target.requestId,confirmation:target.name,base_reset_id:target.resetId||null,
      });
      setTarget(undefined);
      message.success('项目已重置');
      await reload().catch(error=>message.error('项目已重置，刷新状态失败。'+error.message));
      onReset();
    }catch(error){
      setError(error.message);
    }finally{
      pending.current=false;
      setBusy(false);
    }
  }
  return <>
    <p className="project-danger-note">这些操作只影响此项目，而且都无法撤销。</p>
    <div className="project-danger-actions">
      <section>
        <div>
          <h2>重置项目</h2>
          <p>重置会清除项目连接、托管数据、模型、知识和讨论串，并将时区恢复为 UTC。</p>
        </div>
        <Button danger onClick={open}>重置项目</Button>
      </section>
      <WorkspaceAction action="删除项目" record={project}/>
    </div>
    <Modal title="重置项目" centered width={440} open={Boolean(target)} onCancel={()=>setTarget(undefined)} onOk={reset}
      cancelText="取消" okText="重置项目" confirmLoading={busy} closable={!busy} keyboard={!busy} maskClosable={false}
      cancelButtonProps={{disabled:busy}} okButtonProps={{danger:true}}>
      <p>这会清空「{target?.name}」中的模型、知识、讨论串、连接配置和托管数据，时区将恢复为 UTC。项目本身和外部数据库会保留。此操作无法撤销。</p>
      {error&&<Alert showIcon type="error" message={error}/>}
    </Modal>
  </>;
}
