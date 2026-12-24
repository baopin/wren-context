import {requestId} from './browserSupport';
import {useEffect,useState} from 'react';
import {Alert,Button,Form,Input,Select,Space,Switch,message} from 'antd';
import {api} from './api';

type Profile={id:string;label:string;model:string;base_url:string;effort_enabled?:boolean};
export default function HomeModelSettings({embedding=false}:{embedding?:boolean}) {
  const [profiles,setProfiles]=useState<Profile[]>([]);
  const [selected,setSelected]=useState('');
  const [form]=Form.useForm();
  const [busy,setBusy]=useState(false);
  const [dirty,setDirty]=useState(false);
  const endpoint=embedding?'/settings/embeddings':'/settings/home-models';
  const title=embedding?'Embedding 大模型':'备用推理模型';
  function choose(id:string,items:Profile[]){
    setSelected(id);
    form.resetFields();
    if(id)form.setFieldsValue(items.find(item=>item.id===id));
    setDirty(false);
  }
  useEffect(()=>{
    let active=true;
    api(endpoint).then((items:Profile[])=>{
      if(active){setProfiles(items);choose(items[0]?.id||'',items);}
    }).catch(error=>message.error(error.message));
    return ()=>{active=false;};
  },[endpoint]);
  async function save(values:Profile){
    setBusy(true);
    try{
      const id=selected||'m_'+requestId().replace(/-/g,'');
      await api(endpoint+'/'+encodeURIComponent(id),'PUT',values);
      form.setFieldsValue({api_key:undefined});
      const items:Profile[]=await api(endpoint);
      setProfiles(items);
      choose(id,items);
      message.success(title+'已保存');
    }catch(error){message.error(error.message);}
    finally{setBusy(false);}
  }
  async function test(){
    setBusy(true);
    try{
      const result=await api(endpoint+'/'+encodeURIComponent(selected)+'/test','POST',{});
      message.success(embedding?'连接成功，向量维度 '+result.dimensions:'推理模型测试通过');
    }catch(error){message.error(error.message);}
    finally{setBusy(false);}
  }
  return <>
    {embedding?<Alert showIcon message="在首页选择后启用知识向量检索"
      description="问题与已发布的候选知识会发送到所选服务，不发送查询结果。未选择时沿用项目原有的检索方式。"/>:
      <p>在首页的智能体模式中可切换备用推理模型。</p>}
    <Form form={form} layout="vertical" onFinish={save} disabled={busy} onValuesChange={()=>setDirty(true)}
      style={{maxWidth:520,marginTop:16}}>
      <Form.Item label="模型配置">
        <Select aria-label={'选择'+title} value={selected} onChange={id=>choose(id,profiles)}
          options={[...profiles.map(item=>({value:item.id,label:item.label})),{value:'',label:'＋ 新增'+title}]}/>
      </Form.Item>
      <Form.Item name="label" label="显示名称" rules={[{required:true,whitespace:true,message:'请填写首页显示名称'}]}>
        <Input maxLength={80} placeholder="在首页下拉菜单中显示"/>
      </Form.Item>
      <Form.Item name="base_url" label="API 基础地址" rules={[{required:true,whitespace:true,message:'请填写服务地址'}]}
        extra={'填写兼容 OpenAI 的服务地址，不含 '+(embedding?'/embeddings':'/chat/completions')}>
        <Input placeholder="https://your-provider/v1"/>
      </Form.Item>
      <Form.Item name="model" label="模型名" rules={[{required:true,whitespace:true,message:'请填写模型名'}]}>
        <Input maxLength={200} placeholder="服务提供方的模型标识"/>
      </Form.Item>
      <Form.Item name="api_key" label="API Key" rules={!embedding&&!selected?[{required:true,message:'请填写密钥'}]:[]}>
        <Input.Password autoComplete="new-password" placeholder={selected?'留空保留原密钥':embedding?'无需鉴权的服务可留空':'请输入密钥'}/>
      </Form.Item>
      {!embedding&&<Form.Item name="effort_enabled" label="支持推理强度" valuePropName="checked"><Switch/></Form.Item>}
      <Space wrap>
        <Button htmlType="submit" type="primary">保存</Button>
        <Button disabled={!selected||dirty} onClick={test}>测试已保存模型</Button>
      </Space>
    </Form>
  </>;
}
