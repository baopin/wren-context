import {useState} from 'react';
import {Button,Modal} from 'antd';
import {CheckCircleOutlined,CheckOutlined,EyeInvisibleOutlined,EyeOutlined} from '@ant-design/icons';
import {api,setCSRF} from './api';

const categories=[
  {label:'小写字母 (a-z)',pattern:/[a-z]/},
  {label:'大写字母 (A-Z)',pattern:/[A-Z]/},
  {label:'数字 (0-9)',pattern:/[0-9]/},
  {label:'特殊字符（例如 !@#$%^&*）',pattern:/[!-/:-@\[-`{-~]/},
];

function PasswordInput({name,label,value,update,disabled}:{
  name:string;label:string;value:string;update:(value:string)=>void;disabled:boolean;
}){
  const [visible,setVisible]=useState(false);
  const id='change-'+name;
  return <div className="password-field">
    <input id={id} name={name} placeholder=" " required disabled={disabled}
      type={visible?'text':'password'} autoComplete={name==='current'?'current-password':'new-password'}
      value={value} onChange={event=>update(event.target.value)}/>
    <label htmlFor={id}>{label} *</label>
    <button type="button" aria-label={(visible?'隐藏':'显示')+label} aria-pressed={visible}
      disabled={disabled} onClick={()=>setVisible(value=>!value)}>
      {visible?<EyeInvisibleOutlined/>:<EyeOutlined/>}
    </button>
  </div>;
}

function Rule({ok,children}:{ok:boolean;children:React.ReactNode}){
  return <div className={ok?'met':''}><span aria-label={ok?'已满足':'未满足'}>{ok?<CheckOutlined/>:'·'}</span>{children}</div>;
}

export default function PasswordChange({projectId}:{projectId:string}){
  const [open,setOpen]=useState(false);
  const [current,setCurrent]=useState('');
  const [next,setNext]=useState('');
  const [confirm,setConfirm]=useState('');
  const [busy,setBusy]=useState(false);
  const [done,setDone]=useState(false);
  const [error,setError]=useState('');
  const checks=categories.map(rule=>rule.pattern.test(next));
  const enough=Array.from(next).length>=8;
  const variety=checks.filter(Boolean).length>=3;
  const mismatch=confirm!==''&&next!==confirm;
  const same=current!==''&&current===next;
  const valid=Boolean(current&&enough&&variety&&next===confirm&&!same);
  function clear(){setCurrent('');setNext('');setConfirm('');setError('');}
  const home='/projects/'+encodeURIComponent(projectId)+'/home';
  return <>
    <Button htmlType="button" aria-describedby="user-profile-password-help" onClick={()=>{clear();setDone(false);setOpen(true);}}>修改密码</Button>
    <Modal open={open} centered width={400} footer={null} destroyOnClose className="password-dialog"
      closable={!busy&&!done} keyboard={!busy&&!done} maskClosable={false}
      onCancel={()=>{if(!busy&&!done){clear();setOpen(false);}}}>
      {done?<div className="password-success" role="status">
        <CheckCircleOutlined/>
        <h2>密码已修改！</h2>
        <p>你的密码已成功修改。</p>
        <Button type="primary" block href={home}>返回 Wren Context 首页</Button>
      </div>:<form onChange={()=>setError('')} onSubmit={async event=>{
        event.preventDefault();
        if(!valid||busy)return;
        setBusy(true);
        try{
          const result=await api('/auth/password','POST',{current_password:current,new_password:next,confirm_password:confirm});
          setCSRF(result.csrf);clear();setDone(true);
        }catch(e){setError(e.message);}
        finally{setBusy(false);}
      }}>
        <img src="/wren-context-mark.svg" alt="Wren Context" width="56" height="56"/>
        <h2>修改密码</h2>
        <PasswordInput name="current" label="原密码" value={current} update={setCurrent} disabled={busy}/>
        <PasswordInput name="new" label="新密码" value={next} update={setNext} disabled={busy}/>
        <PasswordInput name="confirm" label="确认新密码" value={confirm} update={setConfirm} disabled={busy}/>
        {next&&<div className="password-rules" aria-live="polite">
          <Rule ok={enough}>至少 8 个字符</Rule>
          <Rule ok={variety}>至少包含以下 4 类中的 3 类</Rule>
          {categories.map((category,i)=><Rule key={category.label} ok={checks[i]}>{category.label}</Rule>)}
        </div>}
        {(error||mismatch||same)&&<div role="alert">{error||(mismatch?'两次输入的新密码不一致':'新密码不能与原密码相同')}</div>}
        <Button type="primary" block htmlType="submit" disabled={!valid} loading={busy}>确认修改</Button>
      </form>}
    </Modal>
  </>;
}
