import {useEffect,useMemo,useRef,useState} from 'react';

type Data={answer_heading?:string;independent_groups?:{label:number;category:number;measures:number[]};matrix?:{dimensions:number[];metrics:number[]};incomplete?:boolean;analysis?:{facts:string[];notes:string[];method:string;direction?:string};columns:{name:string;type:string;id:string}[];rows:unknown[][];truncated?:boolean;answer?:string;
  presentation?:{kind:string;dimension:string;measures:string[]}};
const identifier=(name:string)=>/(?:^|[^a-z])id(?:$|[^a-z])|编号|序号|编码|卡号|邮编|手机号|电话|^rank$|^mcc$/i.test(name)||/[a-z](ID|Id)$/.test(name);
const numeric=(v:unknown)=>{
  if(typeof v!=='number' && (typeof v!=='string'||!v.trim()))return null;
  const n=Number(v);
  return Number.isFinite(n)&&Math.abs(n)<=Number.MAX_SAFE_INTEGER?n:null;
};
// An explicit precision applies to measures, never to identifiers or integer counts.
function answerFormat(question:string){
  const digits=question.match(/(?:保留|显示)\s*([0-9零一二两三四五六七八九])\s*位小数/);
  const digit=digits?.[1].replace('两','二');
  const requested=digit==null?undefined:/[0-9]/.test(digit)?Number(digit):'零一二三四五六七八九'.indexOf(digit);
  return (v:unknown,name:string)=>{
    if(v==null)return '—';
    const n=numeric(v);
    if(n==null||identifier(name)||/(?:^|_)id$|编号|代码|编码|^mcc$|年月|月份|年份|year|month|date/i.test(name))return String(v);
    const pct=/[%％]|百分比|_pct$/i.test(name);
    const money=/金额|销售额|收入|运费|薪资|price|amount|revenue|salary/i.test(name);
    const count=Number.isInteger(n)&&/(?:人数|笔数|数量|销量|评价数|员工数|_count)$/i.test(name);
    const measure=!count&&(pct||money||!Number.isInteger(n)||/均|比率|缺陷率|评分|分差|差值|变化值|avg|rate/i.test(name));
    const fixed=measure?requested:undefined;
    return n.toLocaleString('zh-CN',{minimumFractionDigits:fixed??(pct||money?2:0),
      maximumFractionDigits:fixed??(pct?Math.min(10,Math.max(4,2-Math.floor(Math.log10(Math.abs(n)||1)))):money?2:4)})+(pct?'%':'');
  };
}
function presentation(data:Data,question:string,metric?:number){
  const {columns,rows,presentation:hint}=data;
  const format=answerFormat(question);
  if(rows.length<2||data.truncated||data.incomplete)return;
  if(data.matrix && !/散点|scatter|直方图|histogram/i.test(question)){
    if(rows.length>120||/明细表|只要表格|不用图|不需要图|不要图/.test(question))return;
    const {dimensions:[x,s],metrics:series}=data.matrix;
    const i=metric??series[0];
    const dimension=columns[x].name+' × '+columns[s].name,measure=columns[i].name;
    const values=rows.map(r=>({group:String(r[x]),series:String(r[s]),value:numeric(r[i]),label:format(r[i],measure)}));
    const items=new Set(values.map(v=>v.series)).size;
    const groups=new Set(values.map(v=>v.group)).size;
    if(items>10||groups>25||!values.some(v=>v.value!=null))return;
    const group={field:'group',type:'nominal',title:columns[x].name,sort:null};
    const color={field:'series',type:'nominal',title:columns[s].name,sort:null};
    const line=/趋势|折线|trend|line chart/i.test(question)&&groups*items===rows.length;
    const spec:any={width:'container',height:line?260:Math.max(185,groups*(items*22+14)),background:'white',
      data:{values},config:{view:{stroke:null},axis:{labelFontSize:12,labelLimit:205},legend:{orient:'top',labelLimit:160},
        range:{category:['#24676A','#e59637','#8456c7','#44bba4','#ef677c','#78b9ff','#865027','#bf597a','#576474','#6d840b']}}};
    const value={field:'value',type:'quantitative',title:measure,scale:{zero:true}};
    const tooltip=[group,color,{field:'label',type:'nominal',title:measure}];
    if(line){
      spec.mark={type:'line',point:true};
      spec.encoding={x:group,y:value,color,tooltip};
    }else{
      spec.mark={type:'bar',cornerRadiusEnd:3};
      spec.encoding={x:value,y:group,yOffset:{field:'series',sort:null},color,tooltip};
    }
    return {spec,kind:line?'line':'bar',dimension,measure,series,missing:values.some(v=>v.value==null),
      peaks:[],best:null,maxShare:null};
  }
  const histogram=/直方图|histogram/i.test(question);
  const scatter=/散点|scatter/i.test(question);
  if(histogram||scatter){
    const measures=columns.map((col,i)=>({col,i})).filter(({col,i})=>
      /^(int|uint|float|double|decimal)/.test(col.type)&&!identifier(col.name)&&
      rows.every(row=>numeric(row[i])!=null));
    if(measures.length!==(scatter?2:1))return;
    const [a,b]=measures;
    const dimension=a.col.name,measure=scatter?b.col.name:'记录数';
    const accent=typeof document==='undefined'?'#24676A':getComputedStyle(document.body).getPropertyValue('--wren-accent').trim()||'#24676A';
    const spec:any={width:'container',height:250,background:'white',
      data:{values:rows.map(r=>({x:numeric(r[a.i]),y:scatter?numeric(r[b.i]):null}))},
      mark:{type:scatter?'circle':'bar',color:accent,opacity:0.82,tooltip:true},
      encoding:{x:{field:'x',title:dimension,type:'quantitative',...(scatter?{}:{bin:{maxbins:20}})},
        y:{title:measure,type:'quantitative',...(scatter?{field:'y'}:{aggregate:'count'})}}};
    return {spec,kind:scatter?'scatter':'histogram',dimension,measure,series:[] as number[],
      maxShare:null,peaks:[],missing:false,best:undefined};
  }
  if(rows.length>120||columns.length<2)return;
  const byName=(name:string)=>columns.findIndex(c=>c.name===name);
  const isValue=(i:number)=>i>=0&&rows.some(r=>r[i]!=null)&&rows.every(r=>r[i]==null||numeric(r[i])!==null);
  const candidates=columns.map((_,i)=>i).filter(i=>!/^rank$|^排名$|^序号$/i.test(columns[i].name));
  const x=hint&&byName(hint.dimension)>=0?byName(hint.dimension):
    candidates.find(i=>/日期|年月|月份|month|date/i.test(columns[i].name)||!isValue(i))??candidates[0];
  if(x==null||new Set(rows.map(r=>r[x])).size!==rows.length||rows.some(r=>r[x]==null))return;
  const ys=candidates.filter(i=>i!==x&&!identifier(columns[i].name)&&isValue(i));
  const named=hint?.measures?.map(byName).filter(i=>ys.includes(i))||[];
  const kind=/环形|饼图|donut|pie chart/i.test(question)?'donut':/柱状|条形|bar chart/i.test(question)?'bar':
    /趋势|折线|trend|line chart/i.test(question)?'line':hint?.kind&&hint.kind!=='table'?hint.kind:/画图|绘图|用图展示|作图|plot a chart/i.test(question)?'bar':/比较|对比|差异|区别|排名|最多|最少|最高|最低|top/i.test(question)?'bar':hint?.kind;
  if(/明细表|只要表格|不用图|不需要图|不要图/.test(question))return;
  if(!kind||kind==='table'||!ys.length)return;
  const changes=ys.filter(i=>/同比|yoy/i.test(columns[i].name));
  const rate=ys.find(i=>/复购率|repurchase_rate/i.test(columns[i].name));
  const metrics=kind==='line'&&rate!=null&&/复购率/.test(question)?[rate]:
    kind==='line'&&changes.length&&/同比/.test(question)?changes:named.length?named:[ys[0]];
  const indices=metric==null?metrics.slice(0,kind==='line'?4:1):[metric];
  const values=indices.flatMap(i=>rows.map(row=>({
    category:String(row[x]),series:columns[i].name,value:numeric(row[i]),label:format(row[i],columns[i].name),
  })));
  if(kind==='donut'&&(values.some(d=>d.value==null||d.value<0)||!values.some(d=>d.value>0)))return;
  const dimension=columns[x].name,measure=columns[indices[0]].name;
  const category={field:'category',title:dimension,type:'nominal',sort:null};
  const value={field:'value',type:'quantitative',title:indices.length>1?null:measure};
  const tooltip=[category,{field:'series',type:'nominal',title:'指标'},{field:'label',type:'nominal',title:'值'}];
  const accent=typeof document==='undefined'?'#24676A':getComputedStyle(document.body).getPropertyValue('--wren-accent').trim()||'#24676A';
  const spec:any={width:'container',height:kind==='bar'?Math.max(200,rows.length*31):270,
    background:'white',data:{values},config:{view:{stroke:null},axis:{labelFontSize:12,labelColor:'#545961',gridColor:'#dadee4',titleColor:'#737982'},range:{category:[accent,'#44bba4','#ffab32','#8456c7','#ef677c','#78b9ff']}}};
  if(kind==='donut'){
    spec.mark={type:'arc',innerRadius:73,padAngle:0.01};
    spec.encoding={theta:value,color:category,tooltip};
  }else if(kind==='line'){
    spec.encoding={x:{...category,axis:{labelAngle:-35}},y:value,tooltip};
    spec.layer=[{mark:{type:'line',interpolate:'monotone',point:indices.length===1?{filled:true,fill:'white',stroke:accent,strokeWidth:2}:{filled:true,size:32},color:accent},
      encoding:indices.length>1?{color:{field:'series',type:'nominal',title:null}}:{}}];
    if(indices.length===1&&rows.length<=15)spec.layer.push({mark:{type:'text',dy:-14,fontSize:12},encoding:{text:{field:'label'}}});
  }else{
    spec.mark={type:'bar',color:accent,cornerRadiusEnd:3};
    spec.encoding={x:value,y:category,tooltip};
  }
  const best=values.filter(p=>p.series===measure&&p.value!=null).sort((a,b)=>b.value-a.value)[0];
  const maxShare=kind==='donut'&&best?100*best.value/values.reduce((sum,v)=>sum+v.value,0):null;
  const peaks=indices.map(i=>values.filter(p=>p.series===columns[i].name&&p.value!=null)
    .sort((a,b)=>b.value-a.value)[0]).filter(Boolean);
  const missing=values.some(d=>d.value==null);
  const candidatesForComparison=ys.filter(i=>!/人数|顾客数|客户数|customer_count|(^|_)id$/i.test(columns[i].name));
  const compare=kind==='bar'&&/比较|对比|差异|区别|compare|differ/i.test(question);
  const measures=candidatesForComparison.filter(i=>!/记录数|样本数|原始非空数|已标注数|命中数|未知数/.test(columns[i].name));
  const series=named.length?named:compare&&measures.length?measures:[];
  return {spec,kind,best,measure,dimension,maxShare,missing,peaks,series};
}

function InlineChart({plot}:any){
  const host=useRef<HTMLDivElement>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let disposed=false,cleanup:()=>void;
    const target=document.createElement('div');
    host.current.replaceChildren(target);
    setFailed(false);
    import('vega-embed').then(async({default:embed})=>{
      if(disposed)return;
      const instance=await embed(target,plot.spec,{actions:false,renderer:'canvas'});
      if(disposed){instance.finalize();return;}
      const observer=new ResizeObserver(()=>instance.view.resize().runAsync());
      observer.observe(host.current);
      cleanup=()=>{observer.disconnect();instance.finalize();};
    }).catch(()=>{if(!disposed)setFailed(true);});
    return ()=>{disposed=true;cleanup?.();target.remove();};
  },[plot]);
  return <figure className="thread-chart" data-kind={plot.kind}>
    <div ref={host} aria-label={plot.dimension+' · '+plot.measure}/>
    {failed&&<figcaption>图表未能显示，请查看结果表格。</figcaption>}
  </figure>;
}

export default function ThreadAnswer({data,question}:{data:Data;question:string}){
  const {rows,columns}=data;
  const format=answerFormat(question);
  const plots=useMemo(()=>{
    if(data.truncated || data.incomplete)return [];
    if(data.independent_groups){
      const {label,category,measures}=data.independent_groups;
      return [...new Set(rows.map(row=>row[label]))].slice(0,4).map(group=>{
        const dimension=String(group);
        return presentation({columns:[{...columns[category],name:dimension},...measures.map(i=>columns[i])],
          rows:rows.filter(row=>row[label]===group).map(row=>[row[category],...measures.map(i=>row[i])]),
          presentation:{kind:'bar',dimension,measures:measures.map(i=>columns[i].name)}},question);
      }).filter(Boolean);
    }
    const main=presentation(data,question);
    if(!main)return [];
    if(main.kind!=='donut'&&main.series.length>1){
      return main.series.slice(0,4).map(i=>presentation(data,question,i)).filter(Boolean);
    }
    return [main];
  },[data,question]);
  const plot=plots[0];
  const analysis=data.analysis;
  const kpi=rows.length===1&&columns.length<=4&&columns.every((c,i)=>
    /^(int|uint|float|double|decimal)/.test(c.type)&&numeric(rows[0][i])!=null&&!identifier(c.name));
  const single=rows.length===1&&columns.length===1;
  // Summarize the leading row only when the requested ranking is supported by the result.
  const gap=columns.findIndex(c=>/库存缺口|stock_gap|shortfall/i.test(c.name));
  const sku=columns.findIndex(c=>/^sku$/i.test(c.name));
  const firstGap=rows.length&&gap>=0?numeric(rows[0][gap]):null;
  const replenishment=!data.incomplete&&!data.truncated&&/优先补货/.test(question)&&sku>=0&&firstGap!=null&&firstGap>0&&
    rows.every(row=>{const n=numeric(row[gap]);return n!=null&&n>0&&n<=firstGap;});
  const negativeGap=gap>=0&&/库存低于/.test(question)&&rows.some(row=>(numeric(row[gap])??0)<0);
  return <div className="thread-answer">
    {data.answer_heading&&<div><strong>{data.answer_heading}</strong></div>}
    {data.incomplete&&<p role="alert" className="analysis-note">比较范围不完整。{analysis?.notes.join(' ')}</p>}
    {!data.truncated&&!data.incomplete&&!kpi&&!single&&!!analysis?.facts.length&&<section className="analysis-findings" aria-label="分析结论">
      <strong>主要发现</strong>
      <ul>{analysis.facts.map((fact,i)=><li key={i}>{fact}</li>)}</ul>
    </section>}
    {kpi?<div className="thread-kpis">{columns.map((c,i)=><div key={c.id}>
      <span>{c.name}</span><strong>{format(rows[0][i],c.name)}</strong></div>)}</div>:single?<p>{columns[0].name} <strong>{format(rows[0][0],columns[0].name)}</strong>。</p>:
      !rows.length?<p>暂无数据</p>:<div className={data.matrix?"thread-table matrix-table":"thread-table"}><table>
        <thead><tr>{columns.map(c=><th key={c.id}>{c.name}</th>)}</tr></thead>
        <tbody>{rows.slice(0,100).map((row,i)=><tr key={i}>{row.map((v,j)=><td key={j} style={{textAlign:numeric(v)==null?'left':'right'}}>{format(v,columns[j].name)}</td>)}</tr>)}</tbody>
      </table></div>}
    {(rows.length>100||data.truncated)&&<p>仅显示前 {Math.min(100,rows.length)} 行。</p>}
    {!data.incomplete&&analysis?.notes.map((note,i)=><p key={i} className="analysis-note">{note}</p>)}
    {plot&&<>
      {plots.map((item,i)=><InlineChart key={i} plot={item}/>)}
      {!analysis&&<>
      {plot.peaks.length>1?<ul>{plot.peaks.map(v=><li key={v.series}>{v.series}最高的{plot.dimension}为 {v.category}，达到 <strong>{v.label}</strong>。</li>)}</ul>:plot.best&&<p>在返回的结果中，<strong>{plot.best.category}</strong> 的{plot.measure}最高，为 <strong>{plot.best.label}</strong>{plot.maxShare!=null&&<>，占比 <strong>{plot.maxShare.toFixed(2)}%</strong></>}。</p>}
      </>}
      {plot.missing&&<p>部分数据缺失，图中保留空缺。请按可比期间解读趋势。</p>}
    </>}
    {negativeGap&&<p role="alert">库存缺口出现负数，请核对需求量与库存量的相减顺序，再决定补货优先级。</p>}
    {replenishment&&<p>按库存缺口排序，优先补货 <strong>{String(rows[0][sku])}</strong>，缺口为 {format(firstGap,columns[gap].name)}。</p>}
    {data.answer&&<p>{data.answer}</p>}
    {analysis?.direction&&<p><strong>建议进一步核对</strong> {analysis.direction}</p>}
    {analysis&&<small className="muted">{analysis.method==='model'?'本地计算 · 模型辅助解读':analysis.method==='fallback'?'模型解读未完成，已保留本地计算结果':'本地计算'}</small>}
  </div>;
}
