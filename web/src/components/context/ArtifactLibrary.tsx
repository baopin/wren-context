import {useEffect,useState} from 'react';
import {Button,Drawer,Input,Modal,Space,message} from 'antd';
import {api} from './api';

export type ArtifactItem={id:string;title:string;created_at:number;conversation_id:string;pinned:boolean;shared:boolean;editable:boolean};

export default function ArtifactLibrary({items,artifactId,open,onClose,onConversation,onRun,reload}:{
  items:ArtifactItem[];artifactId?:string;open:boolean;onClose:()=>void;
  onConversation:(id:string)=>void;onRun:(value:any)=>void;reload:()=>Promise<void>;
}) {
  const [text,setText]=useState('');
  const [start,setStart]=useState('');
  const [end,setEnd]=useState('');
  const [busy,setBusy]=useState(false);
  useEffect(()=>{if(open){setText('');setStart('');setEnd('');}},[artifactId,open]);
  const act=async (operation:()=>Promise<void>)=>{
    setBusy(true);
    try {await operation();}
    catch(error){message.error(error.message);throw error;}
    finally{setBusy(false);}
  };
  const filtered=items.filter(item=>{
    if(artifactId)return item.id===artifactId;
    const day=new Date(item.created_at*1000).toLocaleDateString('sv-SE');
    return item.title.toLowerCase().includes(text.trim().toLowerCase()) && (!start || day>=start) && (!end || day<=end);
  });
  return <Drawer title="分析产物库" width="min(760px, 100vw)" visible={open} onClose={onClose} destroyOnClose>
    {!artifactId&&<Space wrap><Input.Search aria-label="搜索产物" placeholder="按名称搜索" value={text} onChange={e=>setText(e.target.value)}/>
      <Input aria-label="产物起始日期" value={start} type="date" onChange={e=>setStart(e.target.value)}/>
      <Input aria-label="产物结束日期" value={end} type="date" onChange={e=>setEnd(e.target.value)}/></Space>}
    {!filtered.length && <p className="muted">{items.length?'没有匹配的产物':'暂无产物。完成分析应用后可以保存到这里。'}</p>}
    {filtered.map(item=><section key={item.id} className="panel">
      <h3>{item.title}</h3><p className="muted">{new Date(item.created_at*1000).toLocaleString('zh-CN')} · {item.shared?'项目共享':'个人'}</p>
      <Space wrap>
        <Button loading={busy} onClick={()=>void act(async()=>{
          onRun(await api('/home/artifacts/'+item.id+'/run','POST',{}));onClose();
        }).catch(()=>{})}>运行并打开</Button>
        {item.editable && <>
          <Button onClick={()=>{onConversation(item.conversation_id);onClose();}}>返回讨论串</Button>
          <Button disabled={busy} onClick={()=>void act(async()=>{
            await api('/home/artifacts/'+item.id,'PATCH',{pinned:!item.pinned});await reload();
          }).catch(()=>{})}>{item.pinned?'取消置顶':'置顶'}</Button>
          <Button disabled={busy} onClick={()=>{
            let title=item.title;
            Modal.confirm({title:'产物重命名',content:<Input defaultValue={title} onChange={e=>{title=e.target.value;}}/>,
              onOk:()=>act(async()=>{await api('/home/artifacts/'+item.id,'PATCH',{title});await reload();})});
          }}>重命名</Button>
          <Button danger disabled={busy} onClick={()=>Modal.confirm({title:'删除此产物？',onOk:()=>act(async()=>{
            await api('/home/artifacts/'+item.id,'DELETE');await reload();
          })})}>删除</Button>
        </>}
      </Space>
    </section>)}
  </Drawer>;
}
