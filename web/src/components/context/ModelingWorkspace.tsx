import {useMemo,useState} from 'react';
import dynamic from 'next/dynamic';
import {Alert,Button,Input,Modal,Tooltip,message} from 'antd';
import {ApartmentOutlined,DownOutlined,EyeInvisibleOutlined,EyeOutlined,
  MenuUnfoldOutlined,PlusOutlined,ReloadOutlined,RightOutlined,SearchOutlined} from '@ant-design/icons';
import {Magic} from '@styled-icons/fa-solid/Magic';
import {NODE_TYPE,MORE_ACTION} from '@/utils/enum';
import {ViewIcon} from '@/utils/icons';
import {AssistantIcon,CubeIcon,FieldIcon,FoldIcon,KeyIcon} from '@/components/diagram/customNode/ModelingIcons';
import type {ModelingLayout} from '@/components/diagram';
import type {ClickPayload} from '@/components/diagram/Context';
import {api} from './api';
import {diagramData,displayName,presentationProject,relationFields} from './diagram';
import Details,{MetadataDialog,type ModelSelection} from './ModelingDetails';
import {CalculatedDialog,RelationDialog,TableModelDialog,tableFields,type RelationDraft} from './ModelingForms';
import Recommendations,{type ModelingRoute} from './ModelingRecommendations';

const Diagram=dynamic(()=>import('@/components/diagram'),{ssr:false});
type Editor={type:'metadata'|'calculated'|'columns'|'create'|'relation';key?:string;column?:any;initial?:RelationDraft;base:string};
const keyOf=(kind:string,name:string)=>kind+'/'+encodeURIComponent(name);
const searchMatches=(item:any,search:string)=>(item?.name+' '+displayName(item)).toLowerCase().includes(search);

function IconButton({name,icon,onClick}:any){
  return <Tooltip title={name}><Button type="text" size="small" aria-label={name} icon={icon} onClick={onClick}/></Tooltip>;
}

export default function ModelingWorkspace({project,admin,canEdit,reload,route,navigate,onHome}:{
  project:any;admin:boolean;canEdit:boolean;reload:()=>Promise<void>;route:ModelingRoute;navigate:(route:ModelingRoute)=>void;
  onHome:()=>void;
}){
  const [layout,setLayout]=useState<ModelingLayout>('orbit');
  const [search,setSearch]=useState(''),[expanded,setExpanded]=useState<string[]>([]);
  const [hidden,setHidden]=useState<string[]>([]);
  const [viewsVisible,setViewsVisible]=useState(true);
  const [sidebarOpen,setSidebarOpen]=useState(true),[assistantOpen,setAssistantOpen]=useState(false);
  const [selection,setSelection]=useState<ModelSelection>();
  const [focus,setFocus]=useState<{id:string;inspector?:boolean}>();
  const [editor,setEditor]=useState<Editor>();
  const [viewHelp,setViewHelp]=useState(false);
  const [schema,setSchema]=useState<{loading?:boolean;error?:string;items?:string[]}>();
  const endpoint='/projects/'+project.id;
  const item=selection&&project[selection.kind].find(m=>m.key===selection.key);
  const term=search.trim().toLowerCase();
  const modelMatches=(m:any)=>searchMatches(m.definition,term)||m.definition.columns?.some(c=>searchMatches(c,term));
  const models=useMemo(()=>presentationProject(project).models,[project]);
  const modelsVisible=models.some(model=>!hidden.includes(model.key));
  const displayed=(row:any)=>models.find(m=>m.key===row.key)||row;
  const visibleModels=models.filter(modelMatches);
  const visibleViews=project.views.filter(v=>searchMatches(v.definition,term));
  const data=useMemo(()=>diagramData({...project,models:visibleModels.filter(m=>!hidden.includes(m.key)),views:viewsVisible?visibleViews:[]}),
    [project,models,hidden,viewsVisible,term]);

  function open(type:Editor['type'],key?:string,more?:Partial<Editor>){
    setEditor({type,key,base:project.draft_revision,...more});
  }
  function show(kind:ModelSelection['kind'],key:string,field?:string,center=false){
    setSelection({kind,key,field});
    if(center)setFocus({id:key,inspector:true});
    if(kind==='models'&&!expanded.includes(key))setExpanded(current=>[...current,key]);
  }
  function focusModel(key:string){
    setSelection(undefined);
    setHidden(old=>old.includes(key)?old.filter(id=>id!==key):old);
    setFocus({id:key});
  }
  function clickNode(payload:ClickPayload){
    const node:any=payload.data;
    if(node.nodeType===NODE_TYPE.VIEW)show('views',node.referenceName);
    else if(node.nodeType===NODE_TYPE.MODEL)focusModel(node.referenceName);
    else if(node.columnId)show('models',node.modelName,node.columnId);
  }
  function addNode(payload:ClickPayload){
    const name=(payload.data as any).referenceName;
    if(payload.targetNodeType===NODE_TYPE.CALCULATED_FIELD&&canEdit)open('calculated',name);
    if(payload.targetNodeType===NODE_TYPE.RELATION&&admin)open('relation',name,{initial:{from_model:name}});
  }
  async function confirmRemoval(title:string,kind:string,key:string,fields:string[],remove:()=>Promise<void>){
    try{
      const paths=(await api(endpoint+'/entities/'+keyOf(kind,key)+'/impacts','POST',{fields})).paths;
      Modal.confirm({title,okText:'删除',okButtonProps:{danger:true},cancelText:'取消',
        content:paths.length?<ul>{paths.map(path=><li key={path}>{path}</li>)}</ul>:undefined,
        onOk:async()=>{try{await remove();await reload();}catch(e){message.error(e.message);throw e;}}});
    }catch(e){message.error(e.message);}
  }
  function nodeAction(payload:ClickPayload){
    if(!canEdit)return;
    const node:any=payload.data;
    const action=payload.type;
    if(node.nodeType===NODE_TYPE.RELATION){
      const relation=project.relationships.find(r=>r.name===node.relationId);
      if(!relation)return;
      if(action===MORE_ACTION.DELETE&&admin){
        void confirmRemoval('删除关系？','relationships',relation.name,[],()=>api(endpoint+'/relationships','PUT',{
          relationships:project.relationships.filter(r=>r.name!==relation.name),base_revision:project.draft_revision}));
      }else if(action===MORE_ACTION.EDIT){
        const [from_column,to_column]=relationFields(relation);
        open('relation',node.modelName,{initial:{name:relation.name,join_type:relation.join_type,
          from_model:relation.models[0],to_model:relation.models[1],from_column,to_column}});
      }
      return;
    }
    const kind=node.nodeType===NODE_TYPE.VIEW?'views':'models';
    const model=project[kind].find(m=>m.key===(node.modelName||node.referenceName));
    if(!model)return;
    if(node.columnId){
      const column=model.definition.columns.find(c=>c.name===node.columnId);
      if(!column)return;
      if(action===MORE_ACTION.EDIT&&column.is_calculated)open('calculated',model.key,{column});
      if(action===MORE_ACTION.DELETE&&admin)void confirmRemoval('删除计算字段？',kind,model.key,[column.name],
        ()=>api(endpoint+'/entities/'+keyOf(kind,model.key),'PUT',{
          definition:{...model.definition,columns:model.definition.columns.filter(c=>c.name!==column.name)},
          base_revision:project.draft_revision}));
      return;
    }
    if(action===MORE_ACTION.EDIT)open('metadata',model.key);
    if(action===MORE_ACTION.UPDATE_COLUMNS&&admin)open('columns',model.key);
    if(action===MORE_ACTION.DELETE&&admin)void confirmRemoval('删除 '+displayName(model.definition)+'？',kind,model.key,[],
      async()=>{await api(endpoint+'/entities/'+keyOf(kind,model.key),'DELETE',{base_revision:project.draft_revision});
        setSelection(current=>current?.key===model.key?undefined:current);});
  }
  async function saveEditor(definition:any,sourceKey?:string){
    const candidate=editor.key&&project.models.find(m=>m.key===editor.key);
    const missing=(candidate?.definition.columns||[]).map(c=>c.name).filter(name=>!definition.columns?.some(c=>c.name===name));
    if(missing.length){
      const {paths}=await api(endpoint+'/entities/'+keyOf('models',editor.key)+'/impacts','POST',{fields:missing});
      if(paths.length&&!await new Promise<boolean>(resolve=>Modal.confirm({title:'检查可能受影响的定义',
        content:<ul>{paths.map(path=><li key={path}>{path}</li>)}</ul>,okText:'继续提交',cancelText:'返回检查',
        onOk:()=>resolve(true),onCancel:()=>resolve(false)})))return;
    }
    if(editor.type==='create' && project.setup_source==='database'){
      const primary=definition.primary_key;
      await api(endpoint+'/connection/import','POST',{
        tables:[sourceKey],columns:definition.columns.map(c=>c.name),
        primary_keys:Array.isArray(primary)?primary:primary?[primary]:[],base_revision:editor.base,
      });
    }else{
      await api(endpoint+'/entities/'+keyOf('models',definition.name),'PUT',{definition,base_revision:editor.base});
    }
    setEditor(undefined);await reload();message.success('已保存草稿');
  }
  async function checkSchema(){
    setSchema({loading:true});
    try{
      const tables=await api(endpoint+'/connection/tables');
      const items=[];
      for(const model of project.models){
        const {table_reference:ref,columns=[]}=model.definition;
        if(!ref)continue;
        const table=tables.find(t=>t.schema===ref.schema&&t.table===ref.table&&(!ref.catalog||t.catalog===ref.catalog));
        if(!table){items.push(model.key+' · 来源表未找到');continue;}
        const fields=tableFields(table);
        for(const c of columns.filter(c=>!c.is_calculated&&!c.relationship)){
          const source=fields.find(f=>f.name===c.name);
          if(!source)items.push(model.key+'.'+c.name+' · 来源列未找到');
          else if((source.properties?.source_type||source.type).toLowerCase()!==(c.properties?.source_type||c.type).toLowerCase())
            items.push(model.key+'.'+c.name+' · 来源类型 '+(source.properties?.source_type||source.type));
        }
        const added=fields.filter(c=>!columns.some(existing=>c.name===existing.name));
        for(const c of added)items.push(model.key+'.'+c.name+' · 可用来源列');
      }
      setSchema({items});
    }catch(e){setSchema({error:e.message});}
  }

  const editorModel=editor?.key&&project.models.find(m=>m.key===editor.key);
  const close=()=>setEditor(undefined);

  if(route!=='modeling')return <Recommendations key={route} project={project} admin={admin} canEdit={canEdit}
    route={route} reload={reload} back={()=>navigate('modeling')}/>;

  return <div className="modeling-workspace">
    {sidebarOpen&&<aside className="modeling-sidebar" aria-label="模型和视图">
      <div className="modeling-sidebar-search"><Input aria-label="搜索" placeholder="搜索" allowClear prefix={<SearchOutlined/>}
        value={search} onChange={event=>setSearch(event.target.value)}/></div>
      <div className="modeling-sidebar-content">
        <section aria-label="模型"><header><span>模型 <span>({project.models.length}/200)</span></span><div>
          <IconButton name={modelsVisible?'隐藏所有模型':'显示所有模型'} icon={modelsVisible?<EyeOutlined/>:<EyeInvisibleOutlined/>}
            onClick={()=>setHidden(modelsVisible?models.map(m=>m.key):[])}/>
          {admin&&<><IconButton name="检查 schema 变更" icon={<ReloadOutlined/>} onClick={checkSchema}/>
            <IconButton name="新建模型" icon={<PlusOutlined/>} onClick={()=>open('create')}/></>}
        </div></header>
        <ul>{visibleModels.map(model=>{
          const key=model.key,definition=model.definition;
          const open=expanded.includes(key)||Boolean(term),columns=(definition.columns||[]).filter(c=>!c.relationship);
          const primary=Array.isArray(definition.primary_key)?definition.primary_key:[definition.primary_key];
          return <li key={key}><div className={'modeling-tree-row'+(selection?.key===key&&!selection.field?' modeling-tree-row--selected':'')}>
            <button type="button" className="modeling-disclosure" aria-label={(open?'收起 ':'展开 ')+displayName(definition)}
              aria-expanded={open} onClick={()=>setExpanded(current=>current.includes(key)?current.filter(id=>id!==key):[...current,key])}>
              {open?<DownOutlined/>:<RightOutlined/>}</button>
            <button type="button" className="modeling-tree-label" onClick={()=>focusModel(key)} title={displayName(definition)}
              aria-pressed={focus?.id===key&&!focus.inspector}>
              <CubeIcon/><span>{displayName(definition)}</span></button>
            <span className="modeling-eye" data-hidden={hidden.includes(key)}>
              <IconButton name={(hidden.includes(key)?'显示 ':'隐藏 ')+displayName(definition)}
                icon={hidden.includes(key)?<EyeInvisibleOutlined/>:<EyeOutlined/>}
                onClick={()=>{
                  if(focus?.id===key)setFocus(undefined);
                  setHidden(old=>old.includes(key)?old.filter(id=>id!==key):[...old,key]);
                }}/>
            </span>
          </div>
          {open&&<ul className="modeling-field-list">{columns.filter(c=>!term||searchMatches(c,term)||searchMatches(definition,term)).map(c=><li key={c.name}>
            <button type="button" onClick={()=>show('models',key,c.name,true)}
              className={selection?.key===key&&selection.field===c.name?'modeling-tree-row--selected':undefined} title={displayName(c)}>
              <FieldIcon type={c.type}/><span>{displayName(c)}</span>{primary.includes(c.name)&&<KeyIcon/>}
            </button>
          </li>)}</ul>}</li>;
        })}</ul>
        {!visibleModels.length&&<p>{term?'没有匹配的模型':'暂无模型'}</p>}
        </section>
        <section aria-label="视图"><header><span>视图 <span>({project.views.length})</span></span><div>
          <IconButton name={viewsVisible?'隐藏所有视图':'显示所有视图'} icon={viewsVisible?<EyeOutlined/>:<EyeInvisibleOutlined/>}
            onClick={()=>setViewsVisible(!viewsVisible)}/>
          {admin&&<IconButton name="新建视图" icon={<PlusOutlined/>} onClick={()=>setViewHelp(true)}/>}
        </div></header>
        {visibleViews.length?<ul>{visibleViews.map(view=><li key={view.key}><button type="button" className="modeling-tree-label modeling-view-label"
          onClick={()=>show('views',view.key,undefined,true)}><ViewIcon/><span>{displayName(view.definition)}</span></button></li>)}</ul>:
          <p>{term&&project.views.length?'没有匹配的视图':'暂无视图'}</p>}
        </section>
      </div>
      <footer>
        <IconButton name="收起侧边栏" icon={<FoldIcon/>} onClick={()=>setSidebarOpen(false)}/>
      </footer>
    </aside>}
    <section className="modeling-canvas" aria-label="模型关系图">
      <Diagram data={data} onNodeClick={clickNode} onMoreClick={nodeAction} onAddClick={addNode}
        workspace={{layout,onLayout:setLayout,focus,onClearFocus:()=>setFocus(undefined),canEdit,admin}}/>
      {!sidebarOpen&&<div className="modeling-sidebar-reopen"><IconButton name="展开侧边栏"
        icon={<MenuUnfoldOutlined/>} onClick={()=>setSidebarOpen(true)}/></div>}
      {canEdit&&<div className="modeling-assistant"><Button aria-expanded={assistantOpen} onClick={()=>setAssistantOpen(!assistantOpen)}>
        <AssistantIcon/><span>建模 AI 助理</span>{assistantOpen?<DownOutlined/>:<RightOutlined/>}</Button>
        {assistantOpen&&<div>
          <Button type="text" icon={<Magic size={16}/>} onClick={()=>navigate('recommend-semantics')}>推荐语义</Button>
          {admin&&<Button type="text" icon={<ApartmentOutlined/>} onClick={()=>navigate('recommend-relationships')}>推荐关系</Button>}
        </div>}
      </div>}
    </section>
    {item&&<Details key={selection.kind+item.key} project={project} selection={selection} item={selection.kind==='models'?displayed(item):item} onClose={()=>setSelection(undefined)}
      onEdit={canEdit&&selection.kind==='models'?()=>open('metadata',item.key):undefined}/>}
    {editor?.type==='metadata'&&editorModel&&<MetadataDialog item={editorModel} labels={displayed(editorModel).definition.columns} save={saveEditor} close={close}/>}
    {editor?.type==='calculated'&&editorModel&&<CalculatedDialog item={editorModel} existing={editor.column} close={close}
      save={column=>saveEditor({...editorModel.definition,columns:editor.column?
        editorModel.definition.columns.map(c=>c.name===editor.column.name?column:c):[...editorModel.definition.columns,column]})}/>}
    {(editor?.type==='create'||editor?.type==='columns'&&editorModel)&&<TableModelDialog project={project} item={editorModel}
      save={saveEditor} close={close}/>}
    {editor?.type==='relation'&&<RelationDialog project={project} initial={editor.initial} close={close} save={async value=>{
      await api(endpoint+'/modeling/relationships','PUT',{relationships:[value],base_revision:editor.base});
      close();await reload();message.success('已保存草稿');
    }}/>}
    <Modal open={Boolean(schema)} title="检查 schema 变更" onCancel={()=>setSchema(undefined)} footer={null}>
      {schema?.loading?<p>正在检查…</p>:schema?.error?<Alert showIcon type="error" message={schema.error}/>:
        schema?.items?.length?<ul>{schema.items.map(result=><li key={result}>{result}</li>)}</ul>:<p>未发现来源表或字段变更。</p>}
    </Modal>
    <Modal open={viewHelp} title="如何创建视图？" onCancel={()=>setViewHelp(false)} cancelText="关闭" okText="前往首页"
      onOk={()=>{setViewHelp(false);onHome();}}><p>在首页提问后，将有用的回答保存为视图。</p></Modal>
  </div>;
}
