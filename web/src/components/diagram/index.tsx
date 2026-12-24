import {
  ForwardedRef,
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useState,
  useRef,
} from 'react';
import ReactFlow, {
  MiniMap,
  Background,
  Controls,
  ControlButton,
  useNodesState,
  useEdgesState,
  Edge,
  useReactFlow,
  ReactFlowProvider,
  ReactFlowInstance,
  useStore,
} from 'reactflow';
import { Button, Dropdown, Tooltip } from 'antd';
import { CheckOutlined, DownOutlined, InfoCircleOutlined } from '@ant-design/icons';
import { ModelNode, ViewNode } from './customNode';
import { ModelEdge } from './customEdge';
import Marker from './Marker';
import { DiagramContext, ClickPayload } from './Context';
import { trimId, highlightNodes, highlightEdges } from './utils';
import { Diagram as DiagramData } from '@/utils/data';
import { RefreshIcon } from '@/utils/icons';
import { EDGE_TYPE, NODE_TYPE } from '@/utils/enum';
import { DiagramCreator } from '@/utils/diagram';
import {placeNodes,overview,renderEdges,size} from './layout';
import {PlusOutlined,MinusOutlined,ExpandOutlined,UndoOutlined} from '@ant-design/icons';

// Global ReactFlow style is loaded by pages/_app.

const nodeTypes = {
  [NODE_TYPE.MODEL]: ModelNode,
  [NODE_TYPE.VIEW]: ViewNode,
};
const edgeTypes = {
  [EDGE_TYPE.MODEL]: ModelEdge,
};
const minimapStyle = {
  height: 120,
};

interface Props {
  forwardRef?: ForwardedRef<unknown>;
  data: DiagramData;
  onMoreClick: (data: ClickPayload) => void;
  onNodeClick: (data: ClickPayload) => void;
  onAddClick: (data: ClickPayload) => void;
  workspace?: {
    layout: ModelingLayout;
    onClearFocus:()=>void;
    onLayout: (layout: ModelingLayout) => void;
    focus?: {id: string; inspector?:boolean};
    canEdit: boolean;
    admin: boolean;
  };
}
export type ModelingLayout = 'horizontal' | 'grid' | 'orbit';
const layoutLabels:Record<ModelingLayout,string>={horizontal:'从左到右',grid:'网格',orbit:'轨道'};

const ReactFlowDiagram = forwardRef(function ReactFlowDiagram(
  props: Props,
  ref,
) {
  const { data, onMoreClick, onNodeClick, onAddClick, workspace } = props;
  const layout=workspace?.layout;
  const focus=workspace?.focus;
  const orbit=layout==='orbit';
  const canvasWidth=useStore(state=>state.width);
  const canvasHeight=useStore(state=>state.height);
  const reactFlowInstance=useReactFlow();
  const [zoom,setZoom]=useState(orbit?.7:1);
  const compact=orbit&&zoom<.9;
  useImperativeHandle(ref,()=>reactFlowInstance,[reactFlowInstance]);

  const diagram=useMemo(()=>{
    const result=new DiagramCreator(data).toJsonObject();
    if(!layout)return result;
    const places=placeNodes(result.nodes,result.edges,layout,(data as any).sampleDataset);
    return {...result,nodes:result.nodes.map(n=>{
      const {summary,detail}=places.get(n.id);
      return {...n,position:orbit?summary:detail,data:{...n.data,delta:orbit?
        {x:detail.x-summary.x,y:detail.y-summary.y}:{x:0,y:0}}};
    })};
  },[data,layout]);
  const [nodes,setNodes,onNodesChange]=useNodesState(diagram.nodes);
  const [edges,setEdges,onEdgesChange]=useEdgesState(diagram.edges);
  const detailNodes=useMemo(()=>!layout?nodes:nodes.map(node=>{
    const {x,y}=node.position;
    const delta=node.data.delta;
    return {...node,selected:focus?.id===node.id,position:compact||!delta?node.position:{x:x+delta.x,y:y+delta.y}};
  }),[nodes,focus,compact,layout]);
  const shownEdges=useMemo(()=>layout?renderEdges(edges,detailNodes,compact,focus?.id):edges,
    [layout,edges,detailNodes,compact,focus]);

  useEffect(()=>{
    setNodes(diagram.nodes);
    setEdges(diagram.edges);
  },[diagram,setNodes,setEdges]);

  const fit=useCallback((items=diagram.nodes)=>{
    if(!layout){void reactFlowInstance.fitView({padding:.16,maxZoom:1});return;}
    const view=overview(items,canvasWidth,canvasHeight,orbit);
    setZoom(view.zoom);
    void reactFlowInstance.setViewport(view);
  },[diagram,layout,canvasWidth,canvasHeight,orbit,reactFlowInstance]);

  // Remeasuring nodes during a zoom must not trigger another camera movement.
  const currentNodes=useRef(nodes);
  currentNodes.current=nodes;
  useEffect(()=>{
    if(!canvasWidth||!canvasHeight)return;
    if(!layout){const timer=setTimeout(()=>fit(),65);return ()=>clearTimeout(timer);}
    const item=focus&&diagram.nodes.find(n=>n.id===focus.id);
    if(!item){fit();return;}
    const moved=currentNodes.current.find(n=>n.id===focus.id);
    const point=moved?.data.originalData===item.data.originalData?moved.position:item.position;
    const {width,height}=size(item,false);
    const pane=focus.inspector?Math.max(0,Math.min(760,window.innerWidth*.94,canvasWidth-60)):0;
    const x=point.x+item.data.delta.x+width/2+pane/2.4;
    const y=point.y+item.data.delta.y+Math.min(height/2,canvasHeight/2.4-20);
    void reactFlowInstance.setCenter(x,y,{zoom:1.2,duration:240});
  },[focus,diagram,layout,fit,canvasWidth,canvasHeight,reactFlowInstance]);

  const fitAll=(restore=false)=>{
    if(restore){setNodes(diagram.nodes);setEdges(diagram.edges);}
    workspace?.onClearFocus();
    fit(restore?diagram.nodes:nodes);
  };
  const onEdgeMouseEnter = useCallback(
    (_event: React.MouseEvent, edge: Edge) => {
      if(layout&&compact)return;
      setEdges(highlightEdges([edge.id], true));
      setNodes(
        highlightNodes(
          [edge.source, edge.target],
          [
            trimId(edge.sourceHandle as string),
            trimId(edge.targetHandle as string),
          ],
        ),
      );
    },
    [layout,compact],
  );

  const onEdgeMouseLeave = useCallback(
    (_event: React.MouseEvent, _edge: Edge) => {
      setEdges(highlightEdges([], false));
      setNodes(highlightNodes([], []));
    },
    [],
  );

  const triggerMouseDown = (event: React.MouseEvent | MouseEvent) => {
    const mouseDownEvent = new MouseEvent('mousedown', {
      bubbles: true,
      cancelable: true,
      clientX: event.clientX,
      clientY: event.clientY,
      button: 0,
    });
    document.dispatchEvent(mouseDownEvent);
  };

  const isTargetInDropdown = (target: EventTarget | null) => {
    const dropdowns = document.querySelectorAll('.ant-dropdown');
    return Array.from(dropdowns).some((dropdown) =>
      dropdown.contains(target as Node),
    );
  };

  const dispatchMouseEvent = (event: React.MouseEvent | MouseEvent) => {
    if (!event.isTrusted || isTargetInDropdown(event.target)) return;
    triggerMouseDown(event);
  };

  return (
    <>
      <DiagramContext.Provider value={{ onMoreClick, onNodeClick, onAddClick, workspace:workspace&&{compact,canEdit:workspace.canEdit,admin:workspace.admin} }}>
        <ReactFlow
          nodes={detailNodes}
          edges={shownEdges}
          onNodesChange={changes=>{
            if(!orbit||compact){onNodesChange(changes);return;}
            const deltaById=new Map(nodes.map(n=>[n.id,n.data.delta]));
            onNodesChange(changes.map(change=>{
              if(change.type!=='position'||!change.position)return change;
              const delta=deltaById.get(change.id);
              if(!delta)return change;
              return {...change,position:{x:change.position.x-delta.x,y:change.position.y-delta.y}};
            }));
          }}
          nodesConnectable={!workspace}
          deleteKeyCode={workspace?null:'Backspace'}
          onPaneClick={()=>workspace?.onClearFocus()}
          onEdgesChange={onEdgesChange}
          onEdgeMouseEnter={onEdgeMouseEnter}
          onEdgeMouseLeave={onEdgeMouseLeave}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          maxZoom={workspace?2:1}
          minZoom={workspace?.02:.15}
          defaultViewport={{x:0,y:0,zoom:workspace?.layout==='orbit'?.7:1}}
          onMove={workspace?(_,view)=>setZoom(view.zoom):undefined}
          onPointerDown={(event) => dispatchMouseEvent(event)}
          proOptions={{ hideAttribution: true }}
        >
          <MiniMap style={minimapStyle} nodeColor={workspace?'#bbc0c9':undefined} zoomable pannable />
          <Controls showInteractive={false} showFitView={false} showZoom={!workspace}>
            {workspace&&<>
              <ControlButton title="放大" aria-label="放大" onClick={()=>reactFlowInstance.zoomIn()}><PlusOutlined/></ControlButton>
              <ControlButton title="缩小" aria-label="缩小" onClick={()=>reactFlowInstance.zoomOut()}><MinusOutlined/></ControlButton>
            </>}
            <ControlButton title="适应屏幕" aria-label="适应屏幕" onClick={()=>fitAll()}><ExpandOutlined/></ControlButton>
            <ControlButton onClick={()=>fitAll(true)} title="重置布局" aria-label="重置布局">
              {workspace?<UndoOutlined/>:<RefreshIcon style={{ maxWidth: 24, maxHeight: 24 }} />}
            </ControlButton>
          </Controls>
          <Background gap={workspace?8:16} color={workspace?'#c6cbd2':undefined} size={workspace?.55:1}/>
          {workspace&&<div className="modeling-canvas-options">
            <output aria-label="缩放比例">{Math.round(zoom*100)}%</output>
            <Dropdown trigger={['click']} placement="topLeft" menu={{items:Object.entries(layoutLabels).map(([key,label])=>({
              key,label,icon:key===workspace.layout?<CheckOutlined/>:undefined,
              onClick:()=>{workspace.onClearFocus();workspace.onLayout(key as ModelingLayout);},
            }))}}>
              <Button size="small" aria-label="画布布局">{layoutLabels[workspace.layout]} <DownOutlined/></Button>
            </Dropdown>
            <Tooltip title="拖动画布可平移，使用缩放控件调整大小。">
              <Button type="text" size="small" aria-label="画布操作说明" icon={<InfoCircleOutlined/>}/>
            </Tooltip>
          </div>}
        </ReactFlow>
      </DiagramContext.Provider>

      <Marker />
    </>
  );
});

const Diagram = (props: Props) => {
  return (
    <ReactFlowProvider>
      <ReactFlowDiagram ref={props.forwardRef} {...props} />
    </ReactFlowProvider>
  );
};

export default Diagram;
