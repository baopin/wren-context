import {useEffect,useRef,useState} from 'react';
import {Alert,Button,Empty,Input,Modal,Spin,message} from 'antd';
import {CopyOutlined,SearchOutlined,UploadOutlined,VerifiedOutlined} from '@ant-design/icons';
import {api} from './api';
import BuiltinSkillDetails from './BuiltinSkillDetails';
import analyzeData from '@/content/skills/analyze-data.json';
import dataExport from '@/content/skills/data-export.json';
import genbiApp from '@/content/skills/genbi-app.json';
import generateReport from '@/content/skills/generate-report.json';
import uploadedFiles from '@/content/skills/uploaded-files.json';

type Skill={id:string;label:string;description?:string;builtin?:boolean;ignored_files?:number};
const uploadTitle='上传技能（.zip）';
const maxPackageSize=5*1024*1024;
const documents=new Map([analyzeData,dataExport,genbiApp,generateReport,uploadedFiles].map(skill=>[skill.name,skill]));

export default function HomeSkillSettings({projectId}:{projectId:string}){
  const scope='?project_id='+encodeURIComponent(projectId);
  const [items,setItems]=useState<Skill[]>();
  const [query,setQuery]=useState('');
  const [loadError,setLoadError]=useState('');
  const [open,setOpen]=useState(false);
  const [details,setDetails]=useState({skill:analyzeData,open:false});
  const [uploadError,setUploadError]=useState('');
  const [saving,setSaving]=useState(false);
  const [dragging,setDragging]=useState(false);
  const input=useRef<HTMLInputElement>(null);
  const submitting=useRef(false);

  useEffect(()=>{
    let active=true;
    api('/settings/home-skills'+scope).then(result=>{if(active)setItems(result);})
      .catch(error=>{if(active)setLoadError(error.message);});
    return ()=>{active=false;};
  },[scope]);

  function close(){
    if(submitting.current)return;
    setOpen(false);
    setDragging(false);
    setUploadError('');
  }

  async function importFile(files:FileList|null){
    setDragging(false);
    if(!files?.length||submitting.current)return;
    const file=files[0];
    if(files.length!==1||!/\.zip$/i.test(file.name)||!file.size||file.size>maxPackageSize){
      setUploadError('请选择一个不超过 5 MB 的 .zip 文件。');
      return;
    }

    submitting.current=true;
    setSaving(true);
    setUploadError('');
    try{
      const imported:Skill=await api('/settings/home-skills/import'+scope+'&package_format=true','POST',file);
      setItems(current=>[...(current||[]).filter(item=>item.id!==imported.id),imported]);
      setQuery('');
      setOpen(false);
      message.success(imported.ignored_files?'已上传技能。当前仅载入 SKILL.md。':'已上传技能');
    }catch(error){
      setUploadError(error.message);
    }finally{
      submitting.current=false;
      setSaving(false);
    }
  }

  const search=query.trim().toLowerCase();
  const visible=items?.map(item=>({
    id:item.id,
    name:item.builtin?item.id:item.label,
    description:item.builtin?documents.get(item.id)?.description:item.description,
    builtin:item.builtin,
  })).filter(item=>[item.name,item.description].some(value=>value?.toLowerCase().includes(search)));

  return <>
    <div className="agent-skills-heading">
      <h1>技能</h1>
      <Button icon={<UploadOutlined/>} disabled={!items} onClick={()=>setOpen(true)}>{uploadTitle}</Button>
    </div>
    <p className="agent-skills-description">技能定义了智能体可使用的能力。内置技能由系统提供；你也可以上传自己的技能 zip 文件，其中必须只有一个顶层目录，且目录内包含 SKILL.md。</p>
    <Input className="agent-skills-search" prefix={<SearchOutlined/>} allowClear
      aria-label="按名称或描述搜索技能" placeholder="按名称或描述搜索技能" value={query}
      onChange={event=>setQuery(event.target.value)}/>
    {loadError?<Alert type="error" showIcon message={loadError}/>:!visible?<Spin/>:visible.length===0?
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="未找到匹配的技能"/>:
      <ul className="agent-skills-list" aria-label="技能列表">
        {visible.map(item=>{
          const document=item.builtin?documents.get(item.id):undefined;
          return <li key={item.id} className={document?'agent-skill-clickable':undefined}>
            <h2>{document?<button type="button" className="agent-skill-details-trigger" aria-haspopup="dialog"
              onClick={()=>setDetails({skill:document,open:true})}>{item.name}</button>:item.name}</h2>
            {item.description&&<p>{item.description}</p>}
            {item.builtin&&<span className="agent-skill-builtin"><VerifiedOutlined aria-hidden="true"/>内置</span>}
          </li>;
        })}
      </ul>}
    <BuiltinSkillDetails skill={details.skill} open={details.open}
      onClose={()=>setDetails(current=>({...current,open:false}))}/>
    <Modal title={uploadTitle} open={open} onCancel={close} footer={null} centered width={540}
      closable={!saving} keyboard={!saving} maskClosable={!saving}>
      <div className={'agent-skill-upload'+(dragging?' agent-skill-upload-active':'')}
        onDragOver={event=>{event.preventDefault();if(!submitting.current)setDragging(true);}}
        onDragLeave={event=>{if(!event.currentTarget.contains(event.relatedTarget as Node))setDragging(false);}}
        onDrop={event=>{event.preventDefault();void importFile(event.dataTransfer.files);}}>
        <Button type="text" className="agent-skill-upload-target" loading={saving}
          icon={<CopyOutlined/>} onClick={()=>input.current?.click()}>
          {saving?'正在上传技能':'拖拽文件到此处，或点击上传'}
        </Button>
        <input ref={input} hidden type="file" aria-label="技能 ZIP 文件" accept=".zip"
          onChange={event=>{void importFile(event.currentTarget.files);event.currentTarget.value='';}}/>
      </div>
      {uploadError&&<Alert className="agent-skill-upload-error" type="error" showIcon message={uploadError}/>}
      <div className="agent-skill-requirements">
        <strong>文件要求</strong>
        <ul>
          <li>不超过 5 MB 的 .zip，里面只有一个以技能命名的顶层文件夹，SKILL.md 放在该文件夹内</li>
          <li>SKILL.md 开头为 YAML frontmatter：name 与文件夹名称相同（仅限小写英文字母、数字和连字符），并包含 description</li>
        </ul>
      </div>
    </Modal>
  </>;
}
