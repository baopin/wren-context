import {useEffect,useState} from 'react';
import {Button,Empty,Form,Input,Modal,Select,Space,Tooltip,Tree,message} from 'antd';
import {BookOutlined,CodeOutlined,CompassOutlined,EyeOutlined,FileAddOutlined,FileTextOutlined,FileOutlined,FlagOutlined,FolderAddOutlined,FolderOpenOutlined,UnorderedListOutlined,QuestionCircleOutlined,SearchOutlined,ThunderboltOutlined} from '@ant-design/icons';
import dynamic from 'next/dynamic';
import type {DataNode} from 'antd/lib/tree';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {api} from './api';
import ProjectPublishStatus from './ProjectPublishStatus';

const Editor=dynamic(()=>import('../editor/AceEditor'),{ssr:false});
const basename=(path:string)=>path.split('/').pop();
const parent=(path:string)=>path.split('/').slice(0,-1).join('/');
const builtins=['rules','sql','metrics','glossary','caveats'];
const templates={
  metrics:{title:'指标',icon:'∑',when:'某个数字没有公认的算法时。',description:'GMV、AOV、准时率等标准定义，写明名称、计算方式与排除条件。',content:'---\nname: ""\ndescription: ""\n---\n\n## 计算方式\n'},
  glossary:{title:'术语表',icon:'T',when:'同一个词大家理解不同时。',description:'每个文件一个术语，代理就能按名称引用定义。',content:'---\nterm: ""\ndescription: ""\n---\n\n## 定义\n'},
  sql:{title:'SQL 配对',icon:<CodeOutlined/>,when:'同一个问题总是得到不同的 SQL 时。',description:'以自然语言提出的问题，搭配可回答它的 SQL。智能体会把这些当作参考答案。',content:'---\ntype: sql-pair\nname: ""\nquestion: ""\nusage_notes: ""\n---\n\n## Question\n\n## Answer\n\n```sql\n\n```\n'},
  rules:{title:'行为指引',icon:<FlagOutlined/>,when:'代理知道要算什么，但算法不对时。',description:'代理应遵循的写作规范、首选 join、取整与默认筛选条件。',content:'---\ntype: instruction\nname: ""\napply_when: always\nusage_notes: ""\n---\n\n'},
};
type Article={path:string;content:string;disabled:boolean};
type Draft=Article&{base_revision:string;create?:boolean};
const scopeText='知识以 markdown 形式为智能体提供项目专属的背景信息。';

function Preview({content}:{content:string}){
  const split=content.match(/^\uFEFF?---[\t ]*\r?\n([\s\S]*?)\r?\n---[\t ]*(?:\r?\n|$)/);
  let body=split?content.slice(split[0].length):content;
  const leading=body.match(/^\s*# ([^\r\n]+)\r?\n?/);
  if(leading)body=body.slice(leading[0].length);
  const name=split?.[1].match(/^name:\s*["']?([^\r\n]+?)["']?\s*$/m)?.[1];
  return <article className="knowledge-document">
    {(leading||name)&&<h1>{leading?.[1]||name}</h1>}
    {split?<pre className="knowledge-frontmatter">{split[1]}</pre>:<p className="knowledge-frontmatter-hint">这个文件没有 frontmatter。请在最上方加入像 <code>description: …</code> 这样的标头，智能体才能正确归类。</p>}
    <ReactMarkdown remarkPlugins={[remarkGfm]} disallowedElements={['img']}>{body}</ReactMarkdown>
  </article>;
}

export default function Knowledge({project:p,reload,admin,canEdit=admin,onAsk,selected='',onSelect}:any){
  const [search,setSearch]=useState('');
  const [collapsed,setCollapsed]=useState<string[]>([]);
  const [edit,setEdit]=useState<Draft>();
  const [inline,setInline]=useState<Draft>();
  const [folder,setFolder]=useState<{parent:string;name:string;revision:string}>();
  const [chooser,setChooser]=useState(false);
  const [ai,setAi]=useState<string>();
  const [saving,setSaving]=useState(false);
  const [selectedFolder,setSelectedFolder]=useState('');
  const files:Article[]=p.knowledge||[];
  const selectedPath=selected||(selectedFolder?'':'README.md');
  const article=files.find(file=>file.path===selectedPath);
  const query=search.trim().toLocaleLowerCase();
  const visible=files.filter(file=>(file.path+' '+file.content).toLocaleLowerCase().includes(query));
  const folders:string[]=p.knowledge_folders||[];
  const shownFolders=folders.filter(path=>!builtins.includes(path)||files.some(file=>file.path.startsWith(path+'/'))||folders.some(other=>other.startsWith(path+'/')));
  const root='/projects/'+p.id+'/knowledge';
  const inlineDraft=inline?.path===article?.path?inline:undefined;
  const dirty=!!inlineDraft&&inlineDraft.content!==article?.content;
  const currentFolder=article?parent(article.path):selectedFolder;

  useEffect(()=>{
    if(!dirty)return;
    const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue='';};
    window.addEventListener('beforeunload',warn);
    return ()=>window.removeEventListener('beforeunload',warn);
  },[dirty]);

  function tree(base:string):DataNode[]{
    return [
      ...shownFolders.filter(path=>parent(path)===base&&(!query||path.toLocaleLowerCase().includes(query)||visible.some(file=>file.path.startsWith(path+'/'))||shownFolders.some(child=>child.startsWith(path+'/')&&child.toLocaleLowerCase().includes(query))))
        .map(path=>({key:path,icon:<FolderOpenOutlined/>,title:<span className="knowledge-node"><span>{basename(path)}</span><small>{files.filter(file=>file.path.startsWith(path+'/')).length}</small></span>,children:tree(path)})),
      ...visible.filter(file=>parent(file.path)===base).map(file=>({key:file.path,icon:<FileTextOutlined/>,title:<span title={basename(file.path)}>{basename(file.path)}</span>,isLeaf:true})),
    ];
  }

  function choose(path:string){
    const select=()=>{
      setInline(undefined);
      if(files.some(file=>file.path===path)){setSelectedFolder('');onSelect(path);}
      else{setSelectedFolder(path);onSelect('');}
    };
    if(path===(article?.path||selectedFolder))return;
    if(dirty)Modal.confirm({title:'放弃未保存的 Markdown 更改？',okText:'放弃更改',cancelText:'取消',onOk:select});
    else select();
  }

  function createDraft(path:string,content:string){
    setChooser(false);
    setAi(undefined);
    setEdit({path,content,disabled:false,base_revision:p.draft_revision,create:true});
  }

  async function saveFile(draft:Draft,fromInline=false){
    if(saving)return;
    setSaving(true);
    try{
      let path=draft.path.trim();
      if(draft.create&&!path.endsWith('.md'))path+='.md';
      const response=await api(root,'PUT',{...draft,path});
      setEdit(undefined);
      if(fromInline)setInline({...draft,path,base_revision:response.draft_revision});
      else setInline(undefined);
      await reload();
      setSearch('');
      setCollapsed(items=>items.filter(folder=>!path.startsWith(folder+'/')));
      onSelect(path);
      message.success('已保存草稿');
    }catch(error){message.error(error.message);}
    finally{setSaving(false);}
  }

  async function saveFolder(){
    if(!folder||saving||!folder.name.trim())return;
    setSaving(true);
    const path=[folder.parent,folder.name.trim()].filter(Boolean).join('/');
    try{
      await api(root+'/folders','POST',{path,base_revision:folder.revision});
      await reload();
      setFolder(undefined);
      setSearch('');
      setCollapsed(items=>items.filter(item=>!path.startsWith(item+'/')));
      setSelectedFolder(path);
      setInline(undefined);
      onSelect('');
    }catch(error){message.error(error.message);}
    finally{setSaving(false);}
  }

  function openForm(){
    if(article)setEdit({...article,content:inlineDraft?.content??article.content,base_revision:inlineDraft?.base_revision??p.draft_revision});
  }
  function toggleInline(){
    if(!article)return;
    if(!inlineDraft){setInline({...article,base_revision:p.draft_revision});return;}
    if(dirty)Modal.confirm({title:'保存 Markdown 更改后查看渲染效果？',okText:'保存更改',cancelText:'继续编辑',
      onOk:()=>saveFile(inlineDraft)});
    else setInline(undefined);
  }
  const nodes=tree('');
  function card(key:keyof typeof templates){
    const item=templates[key];
    return <button type="button" className="knowledge-template" onClick={()=>createDraft(key+'/',item.content)} key={key}>
      <strong>{item.icon} {item.title} <code>{key}/</code></strong>
      <span>适用时机：{item.when}</span><small>{item.description}</small>
    </button>;
  }

  return <div className="knowledge-workspace">
    <aside className="knowledge-tree" aria-label="知识库">
      <div className="knowledge-bar">
        <span className="knowledge-sidebar-label">知识库 <Tooltip title={scopeText} placement="bottomLeft" trigger={['hover','focus']}>
          <Button type="text" size="small" aria-label="关于知识库" icon={<QuestionCircleOutlined/>}/>
        </Tooltip></span>
        {canEdit&&<Space size={2}>
          <Button type="text" size="small" title="新建文件夹" aria-label="新建文件夹" icon={<FolderAddOutlined/>}
            onClick={()=>setFolder({parent:selectedFolder,name:'',revision:p.draft_revision})}/>
          <Button type="text" size="small" title="新建文件" aria-label="新建文件" icon={<FileAddOutlined/>} onClick={()=>setChooser(true)}/>
        </Space>}
      </div>
      <div className="knowledge-tree-body">
        <Input aria-label="搜索文件" placeholder="搜索文件…" prefix={<SearchOutlined/>} allowClear value={search} onChange={event=>setSearch(event.target.value)}/>
        {nodes.length?<Tree showIcon blockNode treeData={nodes} selectedKeys={article?[article.path]:selectedFolder?[selectedFolder]:[]}
          expandedKeys={query?shownFolders:shownFolders.filter(path=>!collapsed.includes(path))}
          onExpand={keys=>setCollapsed(shownFolders.filter(path=>!keys.includes(path)))}
          onSelect={(_,event)=>choose(String(event.node.key))}/>:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={query?'没有匹配的文件':'暂无知识文件'}/>}
      </div>
      <ProjectPublishStatus state={p}/>
    </aside>
    <section className="knowledge-preview" aria-label="知识文件">
      <div className="knowledge-bar knowledge-filebar">{article&&<>
        <div className="knowledge-breadcrumb">{parent(article.path)&&<span>{parent(article.path)} / </span>}<strong>{basename(article.path)}</strong>
          <span> · Markdown · {(inlineDraft?.content??article.content).split(/\r?\n/).length} 行</span></div>
        <Space size={6} wrap>
          {!article.disabled&&p.active_release_id&&parent(article.path)==='metrics'&&<Button size="small" onClick={()=>onAsk(basename(article.path).slice(0,-3),'metric')}>围绕指标提问</Button>}
          {canEdit&&<><Button icon={<UnorderedListOutlined/>} onClick={openForm}>在表单中编辑</Button>
            <Button icon={inlineDraft?<EyeOutlined/>:<CodeOutlined/>} onClick={toggleInline}>{inlineDraft?'查看渲染效果':'编辑 Markdown'}</Button></>}
        </Space>
      </>}</div>
      <div className={inlineDraft?'knowledge-content knowledge-content--editing':'knowledge-content'}
        role="region" aria-label="Markdown 内容" tabIndex={inlineDraft?undefined:0}>
      {article?inlineDraft?<div className="knowledge-inline">
        {dirty&&<Space className="knowledge-inline-buttons"><Button onClick={()=>setInline({...article,base_revision:p.draft_revision})}>放弃更改</Button>
          <Button type="primary" loading={saving} onClick={()=>saveFile(inlineDraft,true)}>保存更改</Button></Space>}
        <Editor mode="markdown" theme="tomorrow" name="knowledge-markdown-editor" fontSize={20} width="100%" height="100%"
          value={inlineDraft.content} onChange={content=>setInline({...inlineDraft,content})}
          setOptions={{useWorker:false,tabSize:2,wrap:true}}/>
      </div>:<Preview content={article.content}/>:<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="请选择知识文件"/>}
      </div>
    </section>

    <Modal title="新建文件夹" open={!!folder} centered width={440} destroyOnClose onCancel={()=>setFolder(undefined)}
      onOk={saveFolder} cancelText="取消" okText="创建文件夹" confirmLoading={saving} okButtonProps={{disabled:!folder?.name.trim()}}>
      <Form layout="vertical" onFinish={saveFolder}>
        <Form.Item label="名称" htmlFor="knowledge-folder-name"><Input id="knowledge-folder-name" placeholder="文件夹名称" autoFocus value={folder?.name}
          onChange={event=>setFolder(value=>value&&({...value,name:event.target.value}))}/></Form.Item>
        {selectedFolder&&<Form.Item label="上级文件夹"><Select aria-label="上级文件夹" value={folder?.parent}
          options={[{value:'',label:'知识库'},...folders.map(path=>({value:path,label:path}))]} onChange={path=>setFolder(value=>value&&({...value,parent:path}))}/></Form.Item>}
      </Form>
    </Modal>
    <Modal title="新建文件" open={chooser} centered width={840} footer={null} destroyOnClose onCancel={()=>setChooser(false)}>
      <p>每种格式都为代理提供一组可依赖的字段。请选择与你要记录的内容相符的格式。</p>
      <div className="knowledge-template-group"><BookOutlined/> 定义<p>说明某样东西是什么。问题提到它时，代理会查阅。</p></div>
      <div className="knowledge-template-grid">{card('metrics')}{card('glossary')}</div>
      <div className="knowledge-template-group"><CompassOutlined/> 引导<p>如何回答。无论问题提到什么，都会影响每一次回答。</p></div>
      <div className="knowledge-template-grid">{card('sql')}{card('rules')}</div>
      <button type="button" className="knowledge-template knowledge-template-wide" onClick={()=>createDraft(currentFolder?currentFolder+'/':'','')}>
        <strong><FileOutlined/> 空白文件 <code>任意文件夹</code></strong><small>放在任意文件夹的纯 Markdown。代理仍会读取，但没有信息告诉它这个文件的用途。</small>
      </button>
      <button type="button" className="knowledge-template knowledge-template-wide" onClick={()=>{setChooser(false);setAi('');}}>
        <strong><ThunderboltOutlined/> 使用 AI 创建</strong><small>只要描述你的需求，AI 就会草拟内容并挑选合适的格式。</small>
      </button>
    </Modal>
    <Modal title="使用 AI 创建" open={ai!==undefined} centered onCancel={()=>setAi(undefined)} okText="创建草稿" cancelText="取消"
      confirmLoading={saving} okButtonProps={{disabled:!ai?.trim()}} onOk={async()=>{
        setSaving(true);
        try{const result=await api(root+'/suggest','POST',{prompt:ai});createDraft(result.path,result.content);}
        catch(error){message.error(error.message);}finally{setSaving(false);}
      }}>
      <Input.TextArea aria-label="描述你的需求" placeholder="描述你的需求" rows={5} value={ai} onChange={event=>setAi(event.target.value)}/>
    </Modal>
    <Modal width={900} centered destroyOnClose open={!!edit} wrapClassName="knowledge-form-modal"
      title={<><FileOutlined/> {edit?.create?'新建文件':basename(edit?.path||'')}
        <small>{edit?.content.match(/^---\r?\n/)?'可编辑文件正文及 frontmatter。':'纯 Markdown。没有模板，也没有代理预期的字段。'}</small></>}
      onCancel={()=>setEdit(undefined)} onOk={()=>edit&&saveFile(edit)} cancelText="取消" okText={edit?.create?'创建文件':'保存更改'}
      confirmLoading={saving} okButtonProps={{disabled:!edit?.path.trim()||edit.path.endsWith('/')}}>
      {edit&&<div className="knowledge-form-split">
        <div className="knowledge-form-preview" role="region" aria-label="Markdown 渲染预览" tabIndex={0}>
          <Preview content={edit.content}/>
        </div>
        <Form layout="vertical" className="knowledge-form-fields">
          {edit.create&&<Form.Item label="文件路径" htmlFor="knowledge-file-path"><Input id="knowledge-file-path" placeholder="rules/my-rule.md" value={edit.path}
            onChange={event=>setEdit({...edit,path:event.target.value})}/></Form.Item>}
          <label className="knowledge-form-caption" htmlFor="knowledge-form-markdown">Markdown</label>
        </Form>
        <div className="knowledge-form-source">
          <Input.TextArea id="knowledge-form-markdown" value={edit.content}
            onChange={event=>setEdit({...edit,content:event.target.value})}/>
        </div>
      </div>}
    </Modal>
  </div>;
}
