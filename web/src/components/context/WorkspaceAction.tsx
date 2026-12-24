import {useRef,useState} from 'react';
import {Alert,Button,Input,Modal} from 'antd';
import {api} from './api';

const messages={
  删除项目:'永久删除此项目的连接配置、模型、知识、讨论串、密钥和本地数据。外部数据库不受影响。',
  退出组织:'移除你在这个组织中的成员身份、群组和项目权限。重新加入需要邀请。',
  删除组织:'永久删除组织及其全部项目、本地数据和密钥。所有成员都将失去访问权限，外部数据库不受影响。',
};

export default function WorkspaceAction({action,record}:{
  action:keyof typeof messages;record:{id:string;name:string;public_id:string};
}){
  const [open,setOpen]=useState(false);
  const [value,setValue]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const pending=useRef(false);
  const leave=action==='退出组织';
  async function submit(){
    if(pending.current||value!==record.name)return;
    pending.current=true;
    setBusy(true);setError('');
    try{
      const root=action==='删除项目'?'/projects/':'/organizations/';
      await api(root+encodeURIComponent(record.id)+(leave?'/leave':''),leave?'POST':'DELETE',{
        confirmation:value,public_id:record.public_id,
      });
      window.location.replace('/home');
    }catch(e){
      setError(e.message);pending.current=false;setBusy(false);
    }
  }
  return <section>
    <div><h2>{action}</h2><p>{messages[action]}</p></div>
    <Button danger onClick={()=>{setOpen(true);setValue('');setError('');}}>{action}</Button>
    <Modal title={action} open={open} centered onCancel={()=>{if(!pending.current)setOpen(false);}} onOk={submit}
      confirmLoading={busy} cancelButtonProps={{disabled:busy}} maskClosable={false} keyboard={!busy} closable={!busy}
      cancelText="取消" okText={action} okButtonProps={{danger:true,disabled:!value||value!==record.name}}>
      <p>{messages[action]}</p>
      <label className="project-reset-confirmation">
        输入名称 <strong>{record.name}</strong>（ID {record.public_id}）确认操作
        <Input value={value} autoComplete="off" disabled={busy} onChange={e=>setValue(e.target.value)}/>
      </label>
      {error&&<Alert type="error" showIcon message={error}/>}
    </Modal>
  </section>;
}
