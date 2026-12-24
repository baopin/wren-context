import {useMemo,useState,useRef} from 'react';
import {Modal,Input,Select,Button,message} from 'antd';
import {languages,projectTimezones} from './SettingsMetadata';
import type {Organization,NavigationProject} from './WorkspaceNavigation';
import {api} from './api';

const features=[
  ['M4 20V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H7l-3 3Z','智能体模式：自动进行多步骤探索'],
  ['M12 6Q10 4 7 4H4a1 1 0 0 0-1 1v13h4q3 0 5 2 2-2 5-2h4V5a1 1 0 0 0-1-1h-3q-3 0-5 2v14','知识：自动从对话中积累'],
  ['M9 7l-5 5 5 5m6-10 5 5-5 5','技能：可复用的分析工作流'],
  ['M6 3h12M6 21h12M8 3v4l8 10v4M16 3v4L8 17v4','记忆：跨会话保留上下文'],
  ['M5 5v13q0 1 1 1h14M9 7h2M9 11h9M9 15h6','人工制品：生成图表、仪表盘与报告'],
];
const languageOptions=languages.map(({value,label})=>({value,label:label.split(' - ')[0]}));
type Props={
  kind:'organization'|'project';
  organization?:Organization;
  onCreated:(item:NavigationProject,org?:Organization)=>void;
  onClose:()=>void;
};
export default function WorkspaceCreate({kind,organization,onCreated,onClose}:Props){
  const org=kind==='organization';
  const [details,setDetails]=useState(org);
  const [type,setType]=useState<'agent'|'classic'>('agent');
  const [name,setName]=useState('');
  const [language,setLanguage]=useState('zh-CN');
  const [zone,setZone]=useState(org?'Asia/Shanghai':organization?.timezone||'Asia/Shanghai');
  const zones=useMemo(()=>projectTimezones(zone),[zone]);
  const [saving,setSaving]=useState(false);
  const submitting=useRef(false);
  const inputLabel=org?'组织名称':'项目名称';
  const [error,setError]=useState('');
  async function submit(){
    if(submitting.current)return;
    if(!details){setDetails(true);return;}
    if(!name.trim()){setError('请输入'+inputLabel);return;}
    submitting.current=true;
    setSaving(true);
    try{
      const values={name:name.trim(),timezone:zone};
      if(org){
        const {default_project,...created}=await api('/organizations','POST',values);
        onCreated(default_project,created);
      }else if(organization){
        const project=await api('/projects','POST',{...values,organization_id:organization.id,
          project_type:type,response_language:language});
        onCreated(project);
      }
    }catch(e){message.error(e.message);submitting.current=false;setSaving(false);}
  }
  return <Modal open centered maskStyle={{backgroundColor:"rgba(0,0,0,.34)"}} width={org?440:540} title={org?'创建组织':'新建项目'}
    wrapClassName="workspace-create" footer={null} onCancel={onClose} keyboard={!saving}
    closable={!saving} maskClosable={!saving}>
    <form onSubmit={event=>{event.preventDefault();void submit();}}>
      {!details?<div role="radiogroup" aria-label="项目类型" className="workspace-types">
        {(['agent','classic'] as const).map(value=>
          <label key={value} className={'workspace-type'+(type===value?' checked':'')}>
            <span className="workspace-type-heading">
              {value==='agent'?<>智能体项目<small>推荐</small></>:'Classic 项目'}
              <input type="radio" name="project_type" value={value} checked={type===value}
                aria-label={value==='agent'?'智能体项目':'Classic 项目'} onChange={()=>setType(value)}/>
            </span>
            {value==='agent'?<>
              <span className="workspace-includes">包含哪些功能？</span>
              {features.map(([path,label])=><span className="workspace-feature" key={label}>
                <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
                  stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={path}/></svg>
                {label}
              </span>)}
            </>:<span className="workspace-classic">包含仪表盘、电子表格与所有经典功能。</span>}
          </label>)}
      </div>:<div className="workspace-fields">
        <div><label htmlFor="workspace-name">{inputLabel}</label>
          <Input id="workspace-name" autoFocus={org} required={false} placeholder={inputLabel}
            disabled={saving} value={name} maxLength={org?60:100} status={error?'error':undefined}
            onChange={e=>{setName(e.target.value);setError('');}}/>
          {error&&<div role="alert">{error}</div>}
        </div>
        {!org&&<div><label htmlFor="workspace-language">AI 回应语言</label>
          <Select id="workspace-language" value={language} disabled={saving} options={languageOptions}
            onChange={setLanguage} showSearch optionFilterProp="label"/>
          <small>此设置会影响 AI 回复你时使用的语言。</small>
        </div>}
        <div><label htmlFor="workspace-timezone">时区</label>
          <Select id="workspace-timezone" showSearch optionFilterProp="label" value={zone}
            disabled={saving} options={zones} onChange={setZone}/>
        </div>
      </div>}
      <div className={org?"workspace-actions":"workspace-actions for-project"}>
        {details&&<Button disabled={saving} onClick={org?onClose:()=>setDetails(false)}>{org?'取消':'返回'}</Button>}
        <Button type="primary" key={details?'submit':'next'} loading={saving} htmlType="submit">
          {org?'提交':details?'新建':'下一步'}
        </Button>
      </div>
    </form>
  </Modal>;
}
