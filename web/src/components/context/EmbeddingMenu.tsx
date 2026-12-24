import {useEffect,useRef,useState} from 'react';
import {Button,Popover,message} from 'antd';
import {CheckOutlined,DownOutlined} from '@ant-design/icons';
import {api} from './api';

type Choice={id:string;label:string};
export default function EmbeddingMenu({selected,onChange,disabled}:{
  selected:string;onChange:(id:string)=>void;disabled:boolean;
}){
  const [models,setModels]=useState<Choice[]>([]);
  const [open,setOpen]=useState(false);
  const trigger=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    let active=true;
    api('/home/embeddings').then(items=>{if(active)setModels(items);})
      .catch(error=>{if(active)message.error(error.message);});
    return ()=>{active=false;};
  },[]);
  const label=models.find(m=>m.id===selected)?.label||'Embedding 大模型';
  function close(){setOpen(false);trigger.current?.focus();}
  return <Popover trigger="click" placement="topLeft" open={open} onOpenChange={setOpen}
    overlayClassName="home-model-popover" destroyTooltipOnHide
    content={<section className="home-model-menu" role="dialog" aria-label="选择 Embedding 大模型"
      onKeyDown={e=>{if(e.key==='Escape'){e.stopPropagation();close();}}}>
      <div className="home-model-list">
        {[{id:'',label:'不使用 Embedding'},...models].map(m=><button type="button" key={m.id}
          aria-current={selected===m.id?'true':undefined} disabled={disabled}
          onClick={()=>{onChange(m.id);close();}}>
          <span title={m.label}>{m.label}</span>{selected===m.id&&<CheckOutlined/>}
        </button>)}
        {!models.length&&<p>暂无可用模型，请联系管理员在设置中配置。</p>}
      </div>
    </section>}>
    <Button ref={trigger} type="text" disabled={disabled} aria-label="Embedding 大模型"
      aria-expanded={open} aria-haspopup="dialog" title={label}>
      <span>{label}</span> <DownOutlined/>
    </Button>
  </Popover>;
}
