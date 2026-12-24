import {useEffect,useState} from 'react';
import {Modal,Switch,message} from 'antd';
import {api} from './api';

type Grant={scope:string;enabled:boolean;model:string};
export default function AnalysisPermission({projectId,profile}:{projectId:string;profile:string}){
  const path='/projects/'+encodeURIComponent(projectId)+'/analysis-permission?profile='+encodeURIComponent(profile);
  const [grant,setGrant]=useState<Grant>();
  const [pending,setPending]=useState(false);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let live=true;
    api(path).then(value=>{if(live)setGrant(value);}).catch(()=>{if(live)setFailed(true);});
    return ()=>{live=false;};
  },[path]);
  async function save(enabled:boolean){
    setPending(true);
    try{
      setGrant(await api(path,'PUT',{scope:grant?.scope,enabled}));
      message.success(enabled?'已授权当前项目和模型分析汇总指标':'已关闭汇总指标发送');
    }catch(e){message.error(e instanceof Error?e.message:'保存失败');}
    finally{setPending(false);}
  }
  return <div className="home-review">
    <span>{failed?'无法读取分析授权，请刷新页面':'允许模型解读汇总指标（项目级）'}</span>
    <Switch size="small" aria-label="允许模型解读汇总指标" disabled={!grant||pending} checked={!!grant?.enabled}
      onChange={enabled=>{
        if(!enabled){void save(false);return;}
        Modal.confirm({title:'允许发送汇总指标？',okText:'确认授权',cancelText:'取消',
          content:'对本项目所有用户生效。将向 '+grant?.model+' 发送最多四项数值汇总（数值、极值、差值），不附明细或分组名称。小样本汇总仍可能包含敏感信息。授权会替换之前的模型授权，连接或模型变更后需重新确认。',
          onOk:()=>save(true)});
      }}/>
  </div>;
}
