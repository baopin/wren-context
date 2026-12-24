import {writeClipboard} from './browserSupport';
import PasswordChange from './PasswordFields';
import type {SampleId} from './SampleDatasets';
import {useEffect,useMemo,useState} from 'react';
import {Alert,Button,Form,Input,Select,Spin,Tag,message} from 'antd';
import {CopyOutlined,PlusOutlined} from '@ant-design/icons';
import {api} from './api';
import type {NavigationProject,Organization} from './WorkspaceNavigation';

type FieldKind='includes'|'excludes'|'custom';
type DescriptionField={kind:FieldKind;name?:string;value:string};
export type MetadataProject=NavigationProject&{
  last_reset_id?:string;connection_configured?:boolean;data_source?:string;sample_dataset?:SampleId|null;
  setup_source?:"database"|"csv"|"sample";connection_display_name?:string;
  access?:{role:'owner'|'contributor'|'viewer';modeling:boolean;knowledge:boolean};members?:string[];timezone?:string;response_language?:string;description?:string;description_fields?:DescriptionField[];description_updated_at?:number;
};
type ProjectForm={
  name:string;timezone:string;response_language?:string;description:string;description_fields:DescriptionField[];
};
type Profile={first_name:string;last_name:string;email:string};
const initialZones=['Asia/Shanghai','UTC','America/New_York','Europe/London'];
export const languages=[
  ['ar','阿拉伯语 - العربية'],['az','阿塞拜疆语 - Azərbaycan'],['de','德语 - Deutsch'],['en','英语 - English'],
  ['es','西班牙语 - Español'],['fa','波斯语 - فارسی'],['fr','法语 - Français'],['it','意大利语 - Italiano'],
  ['ja','日语 - 日本語'],['ko','韩语 - 한국어'],['nl','荷兰语 - Nederlands'],['pt','葡萄牙语 - Português'],
  ['ru','俄语 - Русский'],['tr','土耳其语 - Türkçe'],['zh-CN','简体中文 - 简体中文'],['zh-TW','繁体中文 - 繁體中文'],
].map(([value,label])=>({value,label}));
const fieldLabels:Record<FieldKind,string>={includes:'包含',excludes:'不包含',custom:'自定义字段'};

function CopyId({label,value,inline=false}:{label:string;value:string;inline?:boolean}){
  const copy=<Button type="text" size="small" icon={<CopyOutlined aria-hidden="true"/>} aria-label={'复制'+label} onClick={async()=>{
    try{await writeClipboard(value);message.success('已复制');}
    catch{message.error('无法访问剪贴板');}
  }}/>;
  return <Form.Item label={label}>
    <Input readOnly aria-label={label} value={value} suffix={inline?copy:undefined} addonAfter={inline?undefined:copy}/>
  </Form.Item>;
}

function projectValues(project:MetadataProject):ProjectForm{
  return {name:project.name,timezone:project.timezone||'UTC',response_language:project.response_language||undefined,
    description:project.description||'',description_fields:project.description_fields||[]};
}

function changedProjectValues(values:ProjectForm,original:ProjectForm){
  const comparable=(value:ProjectForm)=>({
    name:value.name.trim(),timezone:value.timezone,response_language:value.response_language||'',
    description:value.description?.trim()||'',description_fields:JSON.stringify(
      (value.description_fields||[]).map(field=>({
        kind:field.kind,name:field.kind==='custom'?field.name?.trim()||'':field.kind,
        value:field.value?.trim()||'',
      }))
    ),
  });
  const before=comparable(original);
  const after=comparable(values);
  const changes:Partial<ProjectForm>={};
  if(after.name!==before.name)changes.name=after.name;
  if(after.timezone!==before.timezone)changes.timezone=after.timezone;
  if(after.response_language!==before.response_language)changes.response_language=after.response_language;
  if(after.description!==before.description)changes.description=after.description;
  if(after.description_fields!==before.description_fields)changes.description_fields=values.description_fields;
  return changes;
}

export function projectTimezones(current:string){
  const zones=(Intl as typeof Intl&{supportedValuesOf?:(key:string)=>string[]}).supportedValuesOf?.('timeZone')||[];
  const today=new Date();
  return [...new Set([...initialZones,current,...zones])].map(value=>{
    try{
      const parts=new Intl.DateTimeFormat('en',{timeZone:value,timeZoneName:'longOffset'}).formatToParts(today);
      const offset=parts.find(part=>part.type==='timeZoneName')?.value.replace('GMT','UTC');
      return {value,label:value+' ('+(offset==='UTC'||!offset?'UTC+00:00':offset)+')'};
    }catch{return {value,label:value};}
  });
}

export function ProjectGeneral({project,reload}:{project:MetadataProject;reload:(saved:MetadataProject)=>Promise<void>}) {
  const [form]=Form.useForm<ProjectForm>();
  const [writing,setWriting]=useState(false);
  const [dirty,setDirty]=useState(false);
  const initial=useMemo(()=>projectValues(project),
    [project.name,project.timezone,project.response_language,project.description,project.description_fields]);
  const options=useMemo(()=>projectTimezones(initial.timezone),[initial.timezone]);

  useEffect(()=>{
    form.resetFields();
    form.setFieldsValue(initial);
    setDirty(false);
  },[form,initial,project.id]);

  const fields=Form.useWatch('description_fields',form)||[];
  const checkDirty=()=>setDirty(Object.keys(changedProjectValues(form.getFieldsValue(true),initial)).length>0);
  const updatedAt=project.description_updated_at;
  const updatedText=updatedAt
    ? '更新于 '+new Intl.DateTimeFormat('zh-CN',{dateStyle:'medium',timeStyle:'short',timeZone:initial.timezone}).format(updatedAt*1000)
    : project.description||project.description_fields?.length?'更新时间未记录':'尚未更新';

  return <Form name="project-general" className="project-general-form" form={form} layout="vertical"
    requiredMark={false} initialValues={initial} onValuesChange={checkDirty} onFinish={async values=>{
      const changes=changedProjectValues(values,initial);
      if(!Object.keys(changes).length||writing)return;
      setWriting(true);
      try{
        const saved=await api('/projects/'+project.id,'PATCH',changes);
        await reload(saved);
        setDirty(false);
        message.success('项目设置已保存');
      }catch(error){message.error(error.message);}finally{setWriting(false);}
    }}>
    <div className="project-general-row project-general-identity"><CopyId label="项目 ID" value={project.public_id} inline/></div>
    <div className="project-general-row">
      <Form.Item label="项目名称" name="name" rules={[{required:true,whitespace:true}]}>
        <Input maxLength={100} disabled={writing}/>
      </Form.Item>
    </div>
    <div className="project-general-row">
      <label htmlFor="project-general_response_language">AI 回应语言</label>
      <p id="project-general-language-help">此设置会影响 AI 回复你时使用的语言。</p>
      <Form.Item name="response_language" noStyle>
        <Select aria-label="AI 回应语言" aria-describedby="project-general-language-help" showSearch
          disabled={writing} optionFilterProp="label" placeholder="选择语言" options={languages}/>
      </Form.Item>
    </div>
    <div className="project-general-row project-general-timezone">
      <label htmlFor="project-general_timezone">项目时区</label>
      <p id="project-general-timezone-help">此设置会影响 Wren AI 回答时区相关问题的准确度，以及日期与时间字段的显示方式。</p>
      <Form.Item name="timezone" noStyle>
        <Select aria-label="项目时区" aria-describedby="project-general-timezone-help" showSearch
          disabled={writing} optionFilterProp="label" placeholder="请选择时区" options={options}/>
      </Form.Item>
    </div>

    <section className="project-general-description" aria-labelledby="project-general-description-title">
      <h2 id="project-general-description-title">项目描述 <Tag>MCP</Tag></h2>
      <p>外部智能体通过 MCP 选择项目时会读取这些内容，请勿放入账号密码或机密信息。</p>
      <Form.Item label="描述" name="description">
        <Input.TextArea rows={3} maxLength={1000} showCount={{formatter:({count})=>count+' / 1,000'}}
          disabled={writing} placeholder="简要说明这个项目的数据范围与使用对象，例如：公司费用预算与实绩追踪，供财务与各部门主管使用。"/>
      </Form.Item>
      <Form.List name="description_fields">
        {(rows,{add,remove})=><section aria-label="项目描述字段" className="project-general-fields">
          <h3>字段</h3>
          {!rows.length&&<p>尚未添加字段。可添加包含（includes）、不包含（excludes）或自定义字段。</p>}
          {rows.map(row=>{
            const kind=fields[row.name]?.kind;
            return <div className="settings-summary" key={row.key}>
              <Form.Item name={[row.name,'kind']} rules={[{required:true,message:'选择字段类型'}]}>
                <Select placeholder="选择字段类型" aria-label="选择字段类型" disabled={writing}
                  options={(Object.keys(fieldLabels) as FieldKind[]).map(value=>({
                    value,label:fieldLabels[value],disabled:value!=='custom'&&fields.some((field,i)=>i!==row.name&&field?.kind===value),
                  }))}/>
              </Form.Item>
              <Form.Item label="字段名称" name={[row.name,'name']} hidden={kind!=='custom'}
                rules={kind==='custom'?[{required:true,whitespace:true}]:[]}>
                <Input maxLength={60} disabled={writing}/>
              </Form.Item>
              <Form.Item hidden={!kind} label="字段内容"  name={[row.name,'value']}
                rules={[{required:true,whitespace:true}]}>
                <Input.TextArea rows={2} maxLength={1000} disabled={writing}/>
              </Form.Item>
              <Button type="text" disabled={writing} onClick={()=>remove(row.name)}>移除字段</Button>
            </div>;
          })}
          <Button icon={<PlusOutlined/>} disabled={writing||rows.length>=20} onClick={()=>add({value:''})}>添加字段</Button>
        </section>}
      </Form.List>
      <p className="project-general-updated" role="status">{updatedText}</p>
    </section>
    <div className="project-general-actions">
      <Button disabled={!dirty||writing} onClick={()=>{
        form.resetFields();form.setFieldsValue(initial);setDirty(false);
      }}>放弃更改</Button>
      <Button type="primary" htmlType="submit" loading={writing} disabled={!dirty}>保存</Button>
    </div>
  </Form>;
}

export function OrganizationGeneral({organization,reload}:{organization:Organization;reload:(saved:Organization)=>Promise<void>}){
  const [name,setName]=useState(organization.name);
  const [savedName,setSavedName]=useState(organization.name);
  const [saving,setSaving]=useState(false);
  useEffect(()=>{
    setName(organization.name);
    setSavedName(organization.name);
  },[organization.id,organization.name]);
  const nextName=name.trim();
  const dirty=nextName!==savedName;

  return <Form layout="vertical" className="organization-general-form" onFinish={async()=>{
    if(!nextName||!dirty||saving)return;
    setSaving(true);
    try{
      const saved=await api('/organizations/'+encodeURIComponent(organization.id),'PATCH',{name:nextName});
      setName(saved.name);
      setSavedName(saved.name);
      message.success('组织设置已保存');
      await reload(saved);
    }catch(error){message.error(error.message);}
    finally{setSaving(false);}
  }}>
    <div className="organization-general-row organization-general-id">
      <CopyId label="组织 ID" value={organization.public_id} inline/>
    </div>
    <div className="organization-general-row">
      <label htmlFor="organization-general-name">组织名称</label>
      <p id="organization-general-name-help">该组织的所有成员都会看到此名称，项目切换菜单中也会显示。</p>
      <Input id="organization-general-name" aria-describedby="organization-general-name-help"
        value={name} maxLength={60} disabled={saving} onChange={event=>setName(event.target.value)}/>
    </div>
    <div className="organization-general-actions">
      <Button onClick={()=>setName(savedName)} disabled={!dirty||saving}>放弃更改</Button>
      <Button htmlType="submit" type="primary" loading={saving} disabled={!dirty||!nextName}>保存</Button>
    </div>
  </Form>;
}

export function UserProfile({projectId}:{projectId:string}){
  const [form]=Form.useForm<Profile>();
  const [profile,setProfile]=useState<Profile>();
  const [loadError,setLoadError]=useState('');
  const [saving,setSaving]=useState(false);
  const firstName=(Form.useWatch('first_name',form)??profile?.first_name??'').trim();
  const lastName=(Form.useWatch('last_name',form)??profile?.last_name??'').trim();
  const email=(Form.useWatch('email',form)??profile?.email??'').trim();
  const namesDirty=Boolean(profile&&(firstName!==profile.first_name||lastName!==profile.last_name));
  const dirty=namesDirty||Boolean(profile&&email!==profile.email);

  useEffect(()=>{
    let active=true;
    api('/auth/profile').then(value=>{if(active)setProfile(value);})
      .catch(error=>{if(active)setLoadError(error.message);});
    return ()=>{active=false;};
  },[]);

  if(loadError)return <Alert type="error" showIcon message={loadError}/>;
  if(!profile)return <Spin/>;
  return <>
    <section aria-labelledby="user-profile-basic-title">
      <h2 id="user-profile-basic-title">基本资料</h2>
      <Form name="user-profile" className="user-profile-form" form={form} layout="vertical"
        requiredMark={false} initialValues={profile} onFinish={async values=>{
          if(!dirty||saving)return;
          const first=values.first_name.trim();
          const last=values.last_name.trim();
          if(namesDirty&&(!first||!last))return;

          const changes:Partial<Profile>={};
          if(first!==profile.first_name)changes.first_name=first;
          if(last!==profile.last_name)changes.last_name=last;
          const nextEmail=values.email.trim();
          if(nextEmail!==profile.email)changes.email=nextEmail;
          setSaving(true);
          try{
            const next=await api('/auth/profile','PATCH',changes);
            form.setFieldsValue(next);
            setProfile(next);
            message.success('个人资料已保存');
          }catch(error){message.error(error.message);}finally{setSaving(false);}
        }}>
        <div className="user-profile-row">
          <Form.Item label={<>名字<span className="user-profile-required" aria-hidden="true">*</span></>}
            name="first_name" rules={[{required:namesDirty,whitespace:namesDirty,message:'请输入名字'}]} validateTrigger="onBlur">
            <Input aria-label="名字" aria-required="true" autoComplete="given-name" maxLength={80} disabled={saving}/>
          </Form.Item>
        </div>
        <div className="user-profile-row">
          <Form.Item label={<>姓氏<span className="user-profile-required" aria-hidden="true">*</span></>}
            name="last_name" rules={[{required:namesDirty,whitespace:namesDirty,message:'请输入姓氏'}]} validateTrigger="onBlur">
            <Input aria-label="姓氏" aria-required="true" autoComplete="family-name" maxLength={80} disabled={saving}/>
          </Form.Item>
        </div>
        <div className="user-profile-row">
          <Form.Item label="邮箱" name="email" validateTrigger="onBlur"
            rules={[{type:'email',transform:value=>value?.trim(),message:'请输入有效的邮箱地址'}]}>
            <Input inputMode="email" autoComplete="email" maxLength={254} disabled={saving}/>
          </Form.Item>
        </div>
        <div className="user-profile-actions">
          <Button disabled={!dirty||saving} onClick={()=>{
            form.resetFields();
            form.setFieldsValue(profile);
          }}>放弃更改</Button>
          <Button disabled={!dirty||(namesDirty&&(!firstName||!lastName))||saving} loading={saving}
            htmlType="submit" type="primary">保存</Button>
        </div>
      </Form>
    </section>
    <section className="user-profile-password" aria-labelledby="user-profile-password-title">
      <h2 id="user-profile-password-title">修改密码</h2>
      <p>密码</p>
      <p id="user-profile-password-help">输入原密码并确认新密码。</p>
      <PasswordChange projectId={projectId}/>
    </section>
  </>;
}
