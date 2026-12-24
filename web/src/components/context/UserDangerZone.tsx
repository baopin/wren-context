import {useRef,useState} from 'react';
import {Alert,Button,Modal} from 'antd';
import {api} from './api';

const warning='删除账号会永久删除所有数据与关联，且无法撤销。';

export default function UserDangerZone(){
  const [open,setOpen]=useState(false);
  const [deleting,setDeleting]=useState(false);
  const [error,setError]=useState('');
  const inFlight=useRef(false);

  async function remove(){
    if(inFlight.current)return;
    inFlight.current=true;
    setDeleting(true);
    setError('');
    try{
      await api('/auth/account','DELETE',{confirm:true});
      window.location.replace('/home');
    }catch(error){
      setError(error.message);
      setDeleting(false);
      inFlight.current=false;
    }
  }

  return <>
    <p className="project-danger-note">这会影响你在所有地方的账号，而不只是这个组织。</p>
    <div className="project-danger-actions">
      <section>
        <div>
          <h2>删除账号</h2>
          <p>{warning}</p>
        </div>
        <Button danger onClick={()=>{setError('');setOpen(true);}}>删除账号</Button>
      </section>
    </div>
    <Modal title="删除账号" open={open} centered onCancel={()=>{if(!inFlight.current)setOpen(false);}} onOk={remove}
      okText="删除账号" cancelText="取消" okButtonProps={{danger:true}} confirmLoading={deleting}
      cancelButtonProps={{disabled:deleting}} closable={!deleting} keyboard={!deleting} maskClosable={!deleting}>
      <p>{warning}</p>
      {error&&<Alert showIcon type="error" message={error}/>}
    </Modal>
  </>;
}
