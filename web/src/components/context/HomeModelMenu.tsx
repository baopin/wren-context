import {useRef,useState} from 'react';
import {CheckOutlined,DownOutlined,RightOutlined} from '@ant-design/icons';
import {Button,Popover} from 'antd';

export type ModelChoice={id:string;label:string;effort_enabled:boolean};
const strengths={low:'低',medium:'中',high:'高',xhigh:'极高'} as const;
export type ModelEffort=keyof typeof strengths;

export default function HomeModelMenu({
  models,selectedId,label,effort,effortEnabled,disabled,disabledModel,onModel,onEffort,
}:{
  models:ModelChoice[];selectedId:string;label?:string;effort?:ModelEffort;effortEnabled:boolean;disabled:boolean;
  disabledModel:(id:string)=>boolean;onModel:(id:string)=>void;onEffort:(value:ModelEffort)=>void;
}){
  const [open,setOpen]=useState(false);
  const [strengthOpen,setStrengthOpen]=useState(false);
  const popupContent=useRef<HTMLElement>(null);
  const modelList=useRef<HTMLDivElement>(null);
  const selectedRow=useRef<HTMLButtonElement>(null);
  const strengthButton=useRef<HTMLButtonElement>(null);
  const trigger=useRef<HTMLButtonElement>(null);

  function close(){
    setOpen(false);
    setStrengthOpen(false);
  }

  function showSelectedModel(visible:boolean){
    const row=selectedRow.current;
    const list=modelList.current;
    if(!visible||!row||!list)return;
    const top=row.offsetTop;
    const bottom=top+row.offsetHeight;
    if(top<list.scrollTop)list.scrollTop=top;
    else if(bottom>list.scrollTop+list.clientHeight)list.scrollTop=bottom-list.clientHeight;
  }

  const strengthLabel=effort&&effortEnabled?strengths[effort]:undefined;
  const strengthAvailable=effortEnabled&&!disabled;
  return <Popover trigger="click" placement="topLeft" open={open}
    overlayClassName="home-model-popover" afterOpenChange={showSelectedModel} onOpenChange={next=>next?setOpen(true):close()}
    content={<section className="home-model-menu" id="home-model-options" ref={popupContent} role="dialog"
      aria-label="模型与强度" onKeyDown={event=>{
        if(event.key!=='Escape')return;
        event.stopPropagation();
        if(strengthOpen){setStrengthOpen(false);strengthButton.current?.focus();}
        else{close();trigger.current?.focus();}
      }}>
      <div className="home-model-list" ref={modelList} role="group" aria-label="可用模型">
        {models.map(model=><button key={model.id} ref={selectedId===model.id?selectedRow:undefined} type="button"
          aria-current={selectedId===model.id?'true':undefined} disabled={disabledModel(model.id)}
          onClick={()=>{if(selectedId!==model.id){onModel(model.id);setStrengthOpen(false);}}}>
          <span title={model.label}>{model.label}</span>
          {selectedId===model.id&&<CheckOutlined aria-hidden="true"/>}
        </button>)}
        {!models.length&&<p>暂无可用模型</p>}
      </div>
      <div className="home-model-strength">
        <Popover trigger="click" placement="rightTop" open={strengthAvailable&&strengthOpen} destroyTooltipOnHide
          getPopupContainer={()=>popupContent.current||document.body}
          overlayClassName="home-model-popover home-strength-popover" onOpenChange={setStrengthOpen}
          content={<div id="home-strength-options" role="group" aria-label="模型强度档位">
            {(Object.entries(strengths) as [ModelEffort,string][]).map(([value,text])=><button key={value} type="button"
              aria-current={effort===value?'true':undefined} onClick={()=>{onEffort(value);close();trigger.current?.focus();}}>
              {text}{effort===value&&<CheckOutlined aria-hidden="true"/>}
            </button>)}
          </div>}>
          <button type="button" ref={strengthButton} aria-label="模型强度" aria-expanded={strengthAvailable&&strengthOpen}
            aria-controls={strengthAvailable&&strengthOpen?'home-strength-options':undefined} disabled={!strengthAvailable}>
            <span>{strengthLabel?strengthLabel+' 强度':'强度'}</span>
            {effortEnabled?<RightOutlined aria-hidden="true"/>:<small>当前模型不支持</small>}
          </button>
        </Popover>
      </div>
    </section>}>
    <Button ref={trigger} type="text" aria-label="生成模型" aria-haspopup="dialog" aria-expanded={open}
      aria-controls={open?'home-model-options':undefined}>
      {label||'生成模型'}{strengthLabel?' · '+strengthLabel:''} <DownOutlined aria-hidden="true"/>
    </Button>
  </Popover>;
}
