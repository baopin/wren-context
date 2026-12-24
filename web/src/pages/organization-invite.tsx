import {useEffect,useState} from 'react';
import {Alert,Button,Form,Input,Spin} from 'antd';
import {api,setCSRF} from '@/components/context/api';

export default function OrganizationInvite(){
  const [token,setToken]=useState('');
  const [signedIn,setSignedIn]=useState(false);
  const [ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [accepted,setAccepted]=useState(false);
  const [error,setError]=useState('');
  useEffect(()=>{
    setToken(location.hash.slice(1));
    api('/auth/me').then(user=>{setCSRF(user.csrf);setSignedIn(true);})
      .catch(error=>{if(error.status!==401)setError(error.message);})
      .finally(()=>setReady(true));
  },[]);
  return <main className="login">
    <h1>接受组织邀请</h1>
    {!ready?<Spin/>:accepted?<><Alert type="success" message="邀请已接受"/><Button href="/home">打开 Wren Context</Button></>:
      !token?<Alert showIcon type="error" message="邀请链接无效或已过期"/>:<>
        {error&&<Alert showIcon type="error" message={error}/>}
        <Form layout="vertical" onFinish={async values=>{
          if(busy)return;
          setBusy(true);setError('');
          try{
            await api('/organization-invitations/accept','POST',{token,password:values.password});
            history.replaceState(null,'',location.pathname);
            setAccepted(true);
          }catch(error){setError(error.message);}
          finally{setBusy(false);}
        }}>
          {!signedIn&&<Form.Item label="设置密码" name="password" rules={[{required:true,min:12}]}>
            <Input.Password autoComplete="new-password" maxLength={1000}/>
          </Form.Item>}
          <Button type="primary" htmlType="submit" loading={busy}>接受邀请</Button>
          {!signedIn&&<Button type="link" href="/home" target="_blank" rel="noopener noreferrer">使用现有账号登录</Button>}
        </Form>
      </>}
  </main>;
}
