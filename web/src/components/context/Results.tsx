import {writeClipboard} from './browserSupport';
import {useState} from 'react';
import dynamic from 'next/dynamic';
import {Alert,Button,Select,Space,Tabs,Typography,message} from 'antd';
import PreviewDataContent from '@/components/dataPreview/PreviewDataContent';
const Chart=dynamic(()=>import('@/components/chart'),{ssr:false});
export function PendingResults({text}:{text:string}) {
 return <Tabs className="query-pending" items={[
  {key:'table',label:'结果表格',children:<p className="muted">{text}</p>},
  {key:'sql',label:'SQL 与执行计划',disabled:true},
  {key:'chart',label:'图表',disabled:true},
 ]}/>;
}
function resultTimeFormatter(timeZone?:string){
  if(!timeZone)return undefined;
  try{
    return new Intl.DateTimeFormat('sv-SE',{
      timeZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',
      second:'2-digit',hourCycle:'h23',timeZoneName:'longOffset',
    });
  }catch{return undefined;}
}

function displayCell(cell:unknown,columnType:string,formatter?:Intl.DateTimeFormat){
  if(typeof cell!=='string')return cell;
  const timestamp=formatter&&/^timestamp\[.*\btz=/i.test(columnType)&&
    cell.match(/T\d{2}:\d{2}:\d{2}(\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/);
  if(timestamp&&formatter){
    const date=new Date(cell);
    if(!Number.isNaN(date.valueOf())){
      const parts=Object.fromEntries(formatter.formatToParts(date).map(part=>[part.type,part.value]));
      return parts.year+'-'+parts.month+'-'+parts.day+' '+parts.hour+':'+parts.minute+':'+parts.second+
        (timestamp[1]||'')+' '+(parts.timeZoneName?.replace('GMT','UTC')||'');
    }
  }
  return cell.length>1000?cell.slice(0,1000)+'…（显示已截断）':cell;
}

export type ChartPresentation={color:string;labels:boolean;limit:number};
export default function Results({result:r,initialChart,savedChart,onChart,onUseSql,chartPresentation}:any){
 const timeFormatter=resultTimeFormatter(r.display_timezone);
 const suggestion=initialChart ? undefined : r.chart_suggestion;
 const preferred=savedChart || initialChart || suggestion;
 const [kind,setKind]=useState(preferred?.kind||'bar'),[x,setX]=useState(preferred?.x||r.columns?.[0]?.id),[y,setY]=useState(preferred?.y||r.columns?.[1]?.id),[group,setGroup]=useState(preferred?.group),[aggregate,setAggregate]=useState(preferred?.aggregate);
 const copySql=async (text:string)=>{
  try { await writeClipboard(text); message.success('SQL 已复制'); }
  catch { message.warning('无法自动复制，请选择下方 SQL 原文复制。'); }
 };
 const sqlActions=(value:string)=>value && <Space wrap>
  <Button onClick={()=>copySql(value)}>复制 SQL</Button>
  {onUseSql && <Button onClick={()=>onUseSql(value)}>在编辑器中打开</Button>}
 </Space>;
 if(!r.columns)return <Tabs items={[
  {key:'table',label:'结果表格',disabled:true},
  {key:'sql',label:'SQL 与执行计划',children:<>{sqlActions(r.sql || r.planned_sql)}<pre>{r.planned_sql || r.sql}</pre></>},
  {key:'chart',label:'图表',disabled:true},
 ]} defaultActiveKey="sql"/>;
 const options=r.columns.map(c=>({label:c.name+' · '+c.type,value:c.id}));
 const values=r.rows.map(row=>Object.fromEntries(r.columns.map((c,i)=>[c.id,row[i]])));
 const xc=r.columns.find(c=>c.id===x),yc=r.columns.find(c=>c.id===y);
 const numericType=(type:string)=>/^(u?int|float|double|decimal)/i.test(type);
 const numeric=yc&&numericType(yc.type);
 const xType=kind==='line'&&/^(date|timestamp)/i.test(xc?.type||'')?'temporal':kind==='point'&&numericType(xc?.type||'')?'quantitative':'nominal';
 const unsafe=values.some(row=>(xType==='quantitative'?[x,y]:[y]).some(field=>typeof row[field]==='string'&&(!Number.isFinite(Number(row[field]))||Math.abs(Number(row[field]))>Number.MAX_SAFE_INTEGER)));
 const style:ChartPresentation|undefined=chartPresentation;
 const color=group?{field:group,type:'nominal'}:style?{value:style.color}:undefined;
 const encoding={x:{field:x,type:xType,title:xc?.name},y:{field:y,type:'quantitative',title:yc?.name,aggregate},...(color?{color}:{})};
 const single=kind==='arc'?{mark:{type:'arc',innerRadius:42},encoding:{
   color:{field:x,type:'nominal'},theta:{field:y,type:'quantitative',aggregate}}}:{mark:kind,encoding};
 const spec=style?.labels && ['bar','line'].includes(kind)?{layer:[single,{
   mark:{type:'text',dy:-8},encoding:{...encoding,text:{field:y,type:'quantitative',aggregate,format:',.2~f'}},
 }]}:single;
 const update=(k,v)=>{const c={kind,x,y,group,aggregate,[k]:v};({kind:setKind,x:setX,y:setY,group:setGroup,aggregate:setAggregate}[k])(v);onChart?.(c)};
 return <><Typography.Text type="secondary">{r.row_count} 行 · 版本 {r.release_id} · {r.queried_at}{r.truncated?' · 已达到结果上限，请收窄查询':''}</Typography.Text><Tabs defaultActiveKey={initialChart?'chart':'table'} items={[{key:'table',label:'结果表格',children:r.rows.length===0 ? <Alert showIcon type="info" message="没有符合条件的数据，请检查日期范围和筛选。"/> : <PreviewDataContent columns={r.columns.map(c=>({title:c.name,dataIndex:c.id,key:c.id}))} data={r.rows.map(row=>row.map((cell,i)=>displayCell(cell,r.columns[i].type,timeFormatter)))} loading={false}/>},{key:'chart',label:suggestion&&!r.incomplete?'建议图表':'图表',children:r.incomplete
   ? <Alert type="warning" showIcon message="比较范围不完整，暂不绘图"
       description={r.analysis?.notes?.join(' ')||'请先核对分组和数据范围。'}/>
   : <><Space wrap><Select aria-label="图表类型" value={kind} onChange={v=>update('kind',v)} options={[{value:'bar',label:'柱状图'},{value:'line',label:'折线图'},{value:'point',label:'散点图'},{value:'arc',label:'环形图'}]}/><Select style={{minWidth:160}} value={x} options={options} onChange={v=>update('x',v)}/><Select style={{minWidth:160}} value={y} options={options} onChange={v=>update('y',v)}/><Select allowClear placeholder="分组（可选）" style={{minWidth:130}} value={group} options={options} onChange={v=>update('group',v)}/><Select allowClear placeholder="不再聚合" style={{minWidth:130}} value={aggregate} options={[{value:'sum',label:'求和'},{value:'mean',label:'平均值'},{value:'count',label:'计数'}]} onChange={v=>update('aggregate',v)}/></Space><p className="muted">图表仅展示已返回的数据，数值为近似绘图值；精确值以表格和 CSV 为准。</p>{numeric&&!unsafe?<Chart width={560} height={280} hideActions preserveLayers={Boolean(style)} values={style ? values.slice(0,style.limit) : values} spec={spec as any}/>:<Alert style={{marginTop:15}} type="info" message={r.rows.length?"请选择可安全绘制的数值列；超大整数仍可在表格和 CSV 中精确查看。":"本次查询没有结果，请调整筛选条件。"}/>}</>},{key:'sql',label:'SQL 与执行计划',children:<>{sqlActions(r.sql)}<pre>{r.sql}</pre><details><summary>规划预览 SQL（dry_plan）</summary><pre>{r.planned_sql}</pre></details></>} ]}/></>;
}
