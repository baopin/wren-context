import type {Edge,Node,XYPosition} from 'reactflow';
import {NODE_TYPE} from '@/utils/enum';

type Place = {summary:XYPosition; detail:XYPosition};
type Layout = 'orbit'|'grid'|'horizontal';

// Top-left card positions in graph coordinates for the two reference zoom levels.
// The sample defines placement only. All edges come from the current project.
const olist: Record<string,[number,number,number,number]> = {
  product_category_name_translation:[0,0,0,0],
  products:[158,124,180,194],
  order_items:[378,165,360,360],
  sellers:[598,148,605,332],
  geolocation:[818,223,789,521],
  customers:[588,302,595,692],
  orders:[335,289,335,666],
  order_reviews:[76,325,120,759],
  order_payments:[339,413,339,981],
};
export function size(node:Node, compact:boolean){
  const d=node.data.originalData;
  if(d.nodeType===NODE_TYPE.VIEW)return {width:200,height:72+32*d.fields.length};
  return compact?{width:140,height:44}:{width:100,height:21+16*(3+d.fields.length+d.calculatedFields.length+d.relationFields.length)};
}

export function placeNodes(nodes:Node[],edges:Edge[],layout:Layout,sample?:string){
  const positions=new Map<string,Place>();
  const models=new Map(nodes.map(n=>[n.id,n]));
  const links=new Map<string,Set<string>>(nodes.map(n=>[n.id,new Set<string>()]));
  for(const e of edges){
    links.get(e.source)?.add(e.target);
    links.get(e.target)?.add(e.source);
  }
  if(layout==='orbit'&&sample==='ecommerce'&&nodes.length===Object.keys(olist).length&&
    nodes.every(n=>Object.hasOwnProperty.call(olist,n.id)&&n.type===NODE_TYPE.MODEL)){
    for(const node of nodes){
      const [x,y,dx,dy]=olist[node.id];
      positions.set(node.id,{summary:{x,y},detail:{x:dx,y:dy}});
    }
    // Edited models can grow taller than the original sample.
    for(const node of [...nodes].sort((a,b)=>olist[a.id][3]-olist[b.id][3])){
      const p=positions.get(node.id).detail;
      for(const other of nodes){
        const q=positions.get(other.id).detail;
        if(olist[other.id][3]<olist[node.id][3]&&Math.abs(p.x-q.x)<110)
          p.y=Math.max(p.y,q.y+size(other,false).height+28);
      }
    }
    return positions;
  }

  // Consecutive distance layers must stay adjacent to avoid routing through other cards.
  // Keep standalone tables together so an import without FKs remains readable.
  let top=0,expandedTop=0;
  const visited=new Set<string>();
  const ordered=[...nodes].sort((a,b)=>links.get(b.id).size-links.get(a.id).size);
  function place(layers:string[][],orbit:boolean){
    const heights=layers.map(ids=>ids.reduce((s,id)=>s+size(models.get(id),false).height+56,0));
    const tallest=Math.max(...heights);
    const rows=Math.max(...layers.map(ids=>ids.length));
    layers.forEach((ids,i)=>{
      const column=orbit?i-Math.floor((layers.length-1)/2):i;
      let y=expandedTop+(tallest-heights[i])/2;
      ids.forEach((id,j)=>{
        const detail={x:column*245,y};
        positions.set(id,{summary:{x:column*230,y:top+((rows-ids.length)/2+j)*112},detail});
        y+=size(models.get(id),false).height+56;
      });
    });
    top+=rows*112+20;
    expandedTop+=tallest+24;
  }
  function distanceLayers(root:string,seen:Set<string>){
    const layers=[[root]];
    seen.add(root);
    for(let i=0;i<layers.length;i++){
      const next:string[]=[];
      for(const id of layers[i])for(const other of links.get(id)){
        if(seen.has(other)||!models.has(other))continue;
        next.push(other);seen.add(other);
      }
      if(next.length)layers.push(next);
    }
    return layers;
  }
  if(layout!=='grid'){
    for(const root of ordered){
      if(visited.has(root.id)||!links.get(root.id).size)continue;
      const layers=distanceLayers(root.id,visited);
      // Start orbit at a peripheral model so hubs have neighbours on both sides.
      if(layout==='orbit')place(distanceLayers(layers[layers.length-1][0],new Set()),true);
      else place(layers,false);
    }
  }
  const rest=nodes.filter(n=>!visited.has(n.id));
  if(rest.length){
    const cols=Math.min(rest.length,Math.ceil(Math.sqrt(rest.length*1.4)));
    const grid=Array.from({length:cols},()=>[] as string[]);
    rest.forEach((n,i)=>grid[i%cols].push(n.id));
    place(grid,false);
  }
  return positions;
}

export function overview(nodes:Node[],width:number,height:number,compact:boolean){
  if(!nodes.length)return {x:0,y:0,zoom:compact?.7:1};
  const x=Math.min(...nodes.map(n=>n.position.x));
  const y=Math.min(...nodes.map(n=>n.position.y));
  const w=Math.max(...nodes.map(n=>n.position.x+size(n,compact).width))-x;
  const h=Math.max(...nodes.map(n=>n.position.y+size(n,compact).height))-y;
  const zoom=Math.max(.02,Math.min(compact?.7:1.2,width/(w*1.22),height/(h*1.24)));
  return {x:(width-w*zoom)/2-x*zoom,y:(height-h*zoom)/2-y*zoom,zoom};
}

export function renderEdges(edges:Edge[],nodes:Node[],compact:boolean,focus?:string){
  const byId=new Map(nodes.map(n=>[n.id,n]));
  return edges.map(edge=>{
    const a=byId.get(edge.source),b=byId.get(edge.target);
    if(!a||!b)return edge;
    const same=Math.abs(a.position.x-b.position.x)<size(a,compact).width;
    const right=!same&&b.position.x>a.position.x;
    const left=!same&&!right;
    const start=right?'right':'left',end=left?'right':'left';
    if(compact)return {...edge,type:'smoothstep',pathOptions:{offset:6},sourceHandle:a.id+'_'+start,targetHandle:b.id+'_'+end,
      markerStart:undefined,markerEnd:undefined,style:{stroke:'#bbc0c9',strokeWidth:1.4}};
    const r=edge.data.relation;
    const active=focus===a.id||focus===b.id;
    const flow=active?(r.flowFrom===a.id?'forward':'reverse'):undefined;
    const many=(id:string)=>id===r.fromModelName?r.type.startsWith('MANY'):r.type.endsWith('MANY');
    return {...edge,sourceHandle:edge.sourceHandle.replace(/_(left|right)$/,'_'+start),
      targetHandle:edge.targetHandle.replace(/_(left|right)$/,'_'+end),markerStart:undefined,markerEnd:undefined,
      zIndex:active?1:0,data:{...edge.data,workspace:true,flow,label:r.flowLabel,sourceMany:many(a.id),targetMany:many(b.id)}};
  });
}
