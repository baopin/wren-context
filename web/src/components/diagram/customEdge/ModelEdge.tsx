import { memo, useMemo } from 'react';
import {
  BaseEdge,
  EdgeLabelRenderer,
  EdgeProps,
  getSmoothStepPath,
  Position,
} from 'reactflow';
import styled, { keyframes } from 'styled-components';
import CustomPopover from '../CustomPopover';
import { getJoinTypeText } from '@/utils/data';

const Joint = styled.div`
  position: absolute;
  width: 30px;
  height: 30px;
  opacity: 0;
`;

const moveDashes = keyframes`
  from { stroke-dashoffset: 0; }
  to { stroke-dashoffset: -10; }
`;

const Relationship = styled.g`
  &[data-flow-from] .react-flow__edge-path {
    stroke-dasharray: 2.5 2.5;
    animation: ${moveDashes} 700ms linear infinite;
  }
  &[data-direction='reverse'] .react-flow__edge-path {
    animation-direction: reverse;
  }
  @media (prefers-reduced-motion: reduce) {
    &[data-flow-from] .react-flow__edge-path { animation: none; }
  }
`;

const FieldLabel = styled.span`
  display: block;
  margin: auto;
  max-width: 100%;
  width: fit-content;
  padding: 0 3px;
  border-radius: 6px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: 5.6px;
  line-height: 11px;
  text-align: center;
  font-weight: 500;
  color: #737880;
  border: 0.5px solid #bbc0c9;
  background: white;
  &[data-active='true'] {
    background: var(--wren-accent);
    border-color: var(--wren-accent);
    color: white;
  }
`;

// The end symbols indicate cardinality independently of the dash direction.
function Endpoint({ x, y, side, many, active, color }) {
  const sign = side === Position.Left ? -1 : 1;
  return (
    <g transform={`translate(${x} ${y})`} pointerEvents="none">
      <path
        d={many ? 'M0 -5.5 L7 0 L0 5.5 M0 0 H7' : 'M5 -6 V6'}
        transform={`scale(${sign} 1)`}
        stroke={color} strokeWidth={1.1} fill="none"
      />
      {active && <text x={sign * 8.5} y={-4} textAnchor="middle" fill={color}
        fontSize={many ? 9 : 6}>{many ? '∗' : '1'}</text>}
    </g>
  );
}

const joinLabels = {
  ONE_TO_MANY: '一对多', MANY_TO_ONE: '多对一',
  ONE_TO_ONE: '一对一', MANY_TO_MANY: '多对多',
};

function WorkspaceEdge({
  source, target, sourceX, sourceY, targetX, targetY,
  sourcePosition, targetPosition, data,
}: EdgeProps) {
  const { flow, relation, highlight, label, sourceMany, targetMany } = data;
  const active = Boolean(flow);
  const reverse = flow === 'reverse';
  const color = active ? 'var(--wren-accent)' : '#bbc0c9';
  const self = source === target && sourceY === targetY;
  const sameSide = sourcePosition === targetPosition;
  const startY = self ? sourceY - 5 : sourceY;
  const endY = self ? targetY + 5 : targetY;
  const [path, x, y] = getSmoothStepPath({
    sourceX, sourceY: startY, targetX, targetY: endY,
    sourcePosition, targetPosition,
    offset: sameSide ? 37 : 15, borderRadius: 7,
  });
  // Render in the SVG plane so panning and dragging never place a label above a card.
  const width = sameSide ? 70 : Math.max(20, Math.min(112, Math.abs(sourceX - targetX) - 2));
  return (
    <Relationship
      data-flow-from={active ? (reverse ? target : source) : undefined}
      data-flow-to={active ? (reverse ? source : target) : undefined}
      data-relation={active ? relation.relationId : undefined}
      data-direction={flow}
    >
      <BaseEdge path={path} style={{ stroke: color, strokeWidth: active ? 1.65 : 0.85 }} interactionWidth={9}/>
      <Endpoint x={sourceX} y={startY} side={sourcePosition} many={sourceMany} active={active} color={color}/>
      <Endpoint x={targetX} y={endY} side={targetPosition} many={targetMany} active={active} color={color}/>
      <foreignObject x={x - width / 2} y={y - 6} width={width} height={12} pointerEvents="none">
        <FieldLabel data-active={active}>{label}</FieldLabel>
      </foreignObject>
      {highlight && <EdgeLabelRenderer>
        <CustomPopover visible title="关系" content={
          <CustomPopover.Row gutter={16}>
            <CustomPopover.Col title="从" span={12}>
              {relation.fromModelName}.{relation.fromColumnName}
            </CustomPopover.Col>
            <CustomPopover.Col title="到" span={12}>
              {relation.toModelName}.{relation.toColumnName}
            </CustomPopover.Col>
            <CustomPopover.Col title="类型" span={12}>
              {joinLabels[relation.type] || relation.type}
            </CustomPopover.Col>
            <CustomPopover.Col title="描述">{relation.description || '-'}</CustomPopover.Col>
          </CustomPopover.Row>
        }>
          <Joint style={{ transform: `translate(-50%, -50%) translate(${x}px,${y}px)` }}/>
        </CustomPopover>
      </EdgeLabelRenderer>}
    </Relationship>
  );
}

const ClassicEdge = ({
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerStart,
  markerEnd,
  data,
}: EdgeProps) => {
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const isPopoverShow = data.highlight;
  const style = isPopoverShow
    ? {
        stroke: 'var(--wren-accent)',
        strokeWidth: 1.5,
      }
    : { stroke: 'var(--gray-5)' };

  const relation = useMemo(() => {
    const fromField = `${data.relation.fromModelName}.${data.relation.fromColumnName}`;
    const toField = `${data.relation.toModelName}.${data.relation.toColumnName}`;
    return {
      name: data.relation.name,
      joinType: getJoinTypeText(data.relation.type),
      description: data.relation?.description || '-',
      fromField,
      toField,
    };
  }, [data.relation]);

  return (
    <>
      <BaseEdge
        path={edgePath}
        markerStart={markerStart}
        markerEnd={markerEnd}
        style={style}
      />
      <EdgeLabelRenderer>
        <CustomPopover
          visible={isPopoverShow}
          title="Relationship"
          content={
            <CustomPopover.Row gutter={16}>
              <CustomPopover.Col title="From" span={12}>
                {relation.fromField}
              </CustomPopover.Col>
              <CustomPopover.Col title="To" span={12}>
                {relation.toField}
              </CustomPopover.Col>
              <CustomPopover.Col title="Type" span={12}>
                {relation.joinType}
              </CustomPopover.Col>
              <CustomPopover.Col title="Description">
                {relation.description}
              </CustomPopover.Col>
            </CustomPopover.Row>
          }
        >
          <Joint
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
            }}
          />
        </CustomPopover>
      </EdgeLabelRenderer>
    </>
  );
};

function ModelEdge(props: EdgeProps) {
  return props.data.workspace === true ? <WorkspaceEdge {...props}/> : <ClassicEdge {...props}/>;
}

export default memo(ModelEdge);
