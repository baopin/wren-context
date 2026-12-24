import { memo, useCallback, useContext, useLayoutEffect } from 'react';
import { Button, Dropdown, Typography } from 'antd';
import { MoreOutlined, PlusOutlined } from '@ant-design/icons';
import { useReactFlow, useUpdateNodeInternals } from 'reactflow';
import {
  highlightEdges,
  highlightNodes,
  trimId,
} from '@/components/diagram/utils';
import {
  CachedIcon,
  CustomNodeProps,
  NodeBody,
  NodeHeader,
  StyledNode,
} from '@/components/diagram/customNode/utils';
import MarkerHandle from '@/components/diagram/customNode/MarkerHandle';
import { DiagramContext } from '@/components/diagram/Context';
import Column from '@/components/diagram/customNode/Column';
import { PrimaryKeyIcon, ModelIcon, RelationshipIcon } from '@/utils/icons';
import {
  ComposeDiagram,
  ComposeDiagramField,
  DiagramModel,
} from '@/utils/data';
import { getColumnTypeIcon } from '@/utils/columnType';
import { makeIterable } from '@/utils/iteration';
import { Config } from '@/utils/diagram';
import { MORE_ACTION, NODE_TYPE } from '@/utils/enum';
import {
  ModelDropdown,
  ColumnDropdown,
} from '@/components/diagram/CustomDropdown';
import { AddButton, MoreButton } from '@/components/ActionButton';
import { CubeIcon, FieldIcon, KeyIcon } from './ModelingIcons';

const { Text } = Typography;

export const ModelNode = ({ data,id }: CustomNodeProps<DiagramModel>) => {
  const context = useContext(DiagramContext);
  const workspace=context?.workspace;
  const updateNodeInternals=useUpdateNodeInternals();
  useLayoutEffect(()=>updateNodeInternals(id),[id,workspace?.compact,data.originalData,updateNodeInternals]);
  const onMoreClick = (type: MORE_ACTION) => {
    context?.onMoreClick({
      type,
      data: data.originalData,
    });
  };
  const onNodeClick = () => {
    context?.onNodeClick({
      data: data.originalData,
    });
  };
  const onAddClick = (targetNodeType: NODE_TYPE) => {
    context?.onAddClick({
      targetNodeType,
      data: data.originalData,
    });
  };

  const renderColumns = useCallback(
    (columns: ComposeDiagramField[]) =>
      getColumns(columns, data, workspace?undefined:{ limit: Config.columnsLimit }),
    [data,workspace],
  );

  const action=(label:string,type:NODE_TYPE)=><Button className="nodrag" type="text" size="small" aria-label={label}
    icon={<PlusOutlined/>} onClick={event=>{event.stopPropagation();onAddClick(type);}}/>;
  if(workspace){
    const model=data.originalData;
    const menu=[
      ...(workspace.admin?[{key:MORE_ACTION.UPDATE_COLUMNS,label:'更新列'}]:[]),
      {key:MORE_ACTION.EDIT,label:'编辑元数据'},
      ...(workspace.admin?[{key:MORE_ACTION.DELETE,label:'删除',danger:true}]:[]),
    ];
    return <StyledNode className={workspace.compact?'modeling-node modeling-node--compact':'modeling-node'}
      data-testid={`diagram__model-node__${model.displayName}`}
      onClick={event=>{
        if (!(event.target as Element).closest('button,[role="button"],.ant-dropdown')) onNodeClick();
      }}>
      <NodeHeader className="dragHandle">
        <button className="modeling-node-name" type="button" onClick={onNodeClick} title={model.displayName}>
          <CubeIcon/><span>{model.displayName}</span>
        </button>
        {workspace.compact?<span className="modeling-node-count">{model.fields.length}</span>:
          workspace.canEdit&&<Dropdown trigger={['click']} menu={{items:menu,onClick:event=>onMoreClick(event.key as MORE_ACTION)}}>
            <Button className="nodrag" type="text" size="small" aria-label="模型操作" icon={<MoreOutlined/>}/>
          </Dropdown>}
        <MarkerHandle id={model.id.toString()}/>
      </NodeHeader>
      {!workspace.compact&&<NodeBody className="modeling-node-body">
        <Column.Title show>列 ({model.fields.length})</Column.Title>
        {renderColumns(model.fields)}
        <Column.Title show extra={workspace.canEdit&&action('新建计算字段',NODE_TYPE.CALCULATED_FIELD)}>
          计算字段 ({model.calculatedFields.length})
        </Column.Title>
        {renderColumns(model.calculatedFields)}
        <Column.Title show extra={workspace.admin&&action('新建关系',NODE_TYPE.RELATION)}>
          关系 ({model.relationFields.length})
        </Column.Title>
        {renderColumns(model.relationFields)}
      </NodeBody>}
    </StyledNode>;
  }

  return (
    <StyledNode
      onClick={onNodeClick}
      data-testid={`diagram__model-node__${data.originalData.displayName}`}
      data-guideid={`model-${data.index}`}
    >
      <NodeHeader className="dragHandle">
        <span className="adm-model-header">
          <ModelIcon />
          <Text ellipsis title={data.originalData.displayName}>
            {data.originalData.displayName}
          </Text>
        </span>
        <span>
          <CachedIcon originalData={data.originalData} />
          <ModelDropdown data={data.originalData} onMoreClick={onMoreClick}>
            <MoreButton
              className="gray-1"
              marginRight={-4}
              data-guideid={`edit-model-${data.index}`}
            />
          </ModelDropdown>
        </span>

        <MarkerHandle id={data.originalData.id.toString()} />
      </NodeHeader>
      <NodeBody draggable={false}>
        <Column.Title show={true}>字段</Column.Title>
        {renderColumns(data.originalData.fields)}
        <Column.Title
          show={true}
          extra={
            <AddButton
              className="gray-8"
              marginRight={-8}
              onClick={() => onAddClick(NODE_TYPE.CALCULATED_FIELD)}
            />
          }
        >
          Calculated Fields
        </Column.Title>
        {renderColumns(data.originalData.calculatedFields)}
        <Column.Title
          show={true}
          extra={
            <AddButton
              className="gray-8"
              marginRight={-8}
              onClick={() => onAddClick(NODE_TYPE.RELATION)}
            />
          }
        >
          Relationships
        </Column.Title>
        {renderColumns(data.originalData.relationFields)}
      </NodeBody>
    </StyledNode>
  );
};

export default memo(ModelNode);

const ColumnTemplate = (props) => {
  const { nodeType, id, type, isPrimaryKey, highlight } = props;
  const isRelationship = nodeType === NODE_TYPE.RELATION;
  const isCalculatedField = nodeType === NODE_TYPE.CALCULATED_FIELD;
  const isMoreButtonShow = isCalculatedField || isRelationship;
  const reactflowInstance = useReactFlow();

  const context = useContext(DiagramContext);
  const workspace=context?.workspace;
  const onMoreClick = (type: MORE_ACTION) => {
    context?.onMoreClick({
      type,
      data: props,
    });
  };

  const onMouseEnter = useCallback(
    (_event: React.MouseEvent) => {
      if (!isRelationship) return;
      const { getEdges, setEdges, setNodes } = reactflowInstance;
      const edges = getEdges();
      const relatedEdge = edges.find(
        (edge: any) =>
          trimId(edge.sourceHandle) === id || trimId(edge.targetHandle) === id,
      );

      // skip to highlight & open relationship popup if no related edge
      if (!relatedEdge) return;

      setEdges(highlightEdges([relatedEdge?.id], true));
      setNodes(
        highlightNodes(
          [relatedEdge.source, relatedEdge.target],
          [trimId(relatedEdge.sourceHandle), trimId(relatedEdge.targetHandle)],
        ),
      );
    },
    [reactflowInstance],
  );
  const onMouseLeave = useCallback(
    (_event: React.MouseEvent) => {
      if (!isRelationship) return;
      const { setEdges, setNodes } = reactflowInstance;
      setEdges(highlightEdges([], false));
      setNodes(highlightNodes([], []));
    },
    [reactflowInstance],
  );

  const onMoreMouseEnter = useCallback(
    (event: React.MouseEvent) => {
      onMouseLeave(event);
    },
    [reactflowInstance],
  );

  const onMoreMouseLeave = useCallback(
    (event: React.MouseEvent) => {
      onMouseEnter(event);
    },
    [reactflowInstance],
  );

  const onMenuEnter = useCallback(
    (event: React.MouseEvent) => {
      onMouseLeave(event);
    },
    [reactflowInstance],
  );

  const content=(
    <Column
      {...props}
      key={id}
      className={highlight.includes(id) ? 'bg-gray-3' : undefined}
      icon={isRelationship ? workspace?<RelationshipIcon/>:<ModelIcon /> : workspace?<FieldIcon type={type}/>:getColumnTypeIcon({ type })}
      extra={
        <>
          {isPrimaryKey && (workspace?<KeyIcon/>:<PrimaryKeyIcon/>)}
          {workspace?.canEdit&&isMoreButtonShow&&<Dropdown trigger={['click']} menu={{
            items:[{key:MORE_ACTION.EDIT,label:'编辑'},...(workspace.admin?[{key:MORE_ACTION.DELETE,label:'删除',danger:true}]:[])],
            onClick:event=>onMoreClick(event.key as MORE_ACTION),
          }}>
            <Button className="nodrag" size="small" type="text" aria-label={isRelationship?'关系操作':'计算字段操作'}
              icon={<MoreOutlined/>} onClick={event=>event.stopPropagation()}/>
          </Dropdown>}
          {!workspace&&isMoreButtonShow && (
            <ColumnDropdown
              data={props}
              onMoreClick={onMoreClick}
              onMenuEnter={onMenuEnter}
            >
              <MoreButton
                className="gray-8"
                marginRight={-4}
                onMouseEnter={onMoreMouseEnter}
                onMouseLeave={onMoreMouseLeave}
              />
            </ColumnDropdown>
          )}
        </>
      }
      onMouseLeave={workspace?undefined:onMouseLeave}
      onMouseEnter={workspace?undefined:onMouseEnter}
    />
  );
  return workspace&&!isRelationship?<div className="modeling-canvas-column" role="button" tabIndex={0}
    onClick={()=>context?.onNodeClick({data:props})}
    onKeyDown={event=>{if(event.target===event.currentTarget&&(event.key==='Enter'||event.key===' ')){
      event.preventDefault();context?.onNodeClick({data:props});
    }}}>{content}</div>:content;
};

const ColumnIterator = makeIterable(ColumnTemplate);

const getColumns = (
  columns: ComposeDiagramField[],
  data: CustomNodeProps<ComposeDiagram>['data'],
  pagination?: { limit: number },
) => {
  const moreCount = pagination ? columns.length - pagination.limit : 0;
  const slicedColumns = pagination
    ? columns.slice(0, pagination.limit)
    : columns;
  return (
    <>
      <ColumnIterator
        data={slicedColumns}
        highlight={data.highlight}
        modelId={data.originalData.modelId}
      />
      {moreCount > 0 && <Column.MoreTip count={moreCount} />}
    </>
  );
};
