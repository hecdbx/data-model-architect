import React, { useMemo, useCallback, useEffect } from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  Handle,
  Position,
} from 'reactflow';
import 'reactflow/dist/style.css';

/* ─── Custom Entity Node ──────────────────────────────────────── */
function EntityNode({ data }) {
  const { label, layer, columns } = data;
  const displayColumns = columns?.slice(0, 12) || [];
  const remaining = (columns?.length || 0) - displayColumns.length;

  return (
    <div className="entity-node">
      <Handle type="target" position={Position.Left} style={{ background: '#3b82f6', width: 8, height: 8 }} />
      <div className={`entity-node-header ${layer}`}>
        <span style={{ fontSize: 11, opacity: 0.7 }}>
          {layer === 'fact' ? '▣' : layer === 'dimension' ? '◈' : layer === 'hub' ? '⬡' : layer === 'link' ? '◇' : layer === 'satellite' ? '◎' : '▤'}
        </span>
        {label}
      </div>
      <div className="entity-node-body">
        {displayColumns.map((col, idx) => (
          <div key={idx} className="entity-node-col">
            {col.is_primary_key ? (
              <span className="col-badge pk">PK</span>
            ) : col.is_foreign_key ? (
              <span className="col-badge fk">FK</span>
            ) : (
              <span style={{ width: 16 }} />
            )}
            <span className="entity-node-col-name">{col.name}</span>
            <span className="entity-node-col-type">{col.type}</span>
          </div>
        ))}
        {remaining > 0 && (
          <div className="entity-node-col" style={{ justifyContent: 'center', color: 'var(--text-muted)', fontSize: 10 }}>
            +{remaining} more columns
          </div>
        )}
      </div>
      <Handle type="source" position={Position.Right} style={{ background: '#8b5cf6', width: 8, height: 8 }} />
    </div>
  );
}

const nodeTypes = { entity: EntityNode };

/* ─── Layout Helper ───────────────────────────────────────────── */
function computeLayout(entities, relationships) {
  // Group entities by layer
  const layerOrder = ['bronze', 'silver', 'gold', 'hub', 'link', 'satellite', 'fact', 'dimension'];
  const groups = {};

  entities.forEach((entity) => {
    const layer = entity.layer || 'other';
    if (!groups[layer]) groups[layer] = [];
    groups[layer].push(entity);
  });

  const nodes = [];
  let xOffset = 0;
  const xGap = 320;
  const yGap = 50;

  // Sort layers in the defined order
  const sortedLayers = Object.keys(groups).sort((a, b) => {
    const ai = layerOrder.indexOf(a);
    const bi = layerOrder.indexOf(b);
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi);
  });

  sortedLayers.forEach((layer) => {
    const layerEntities = groups[layer];
    let yOffset = 0;

    layerEntities.forEach((entity) => {
      const colCount = entity.columns?.length || 0;
      const nodeHeight = 40 + Math.min(colCount, 12) * 22 + 16;

      nodes.push({
        id: entity.name,
        type: 'entity',
        position: { x: xOffset, y: yOffset },
        data: {
          label: entity.name,
          layer: entity.layer,
          columns: entity.columns || [],
        },
      });

      yOffset += nodeHeight + yGap;
    });

    xOffset += xGap;
  });

  // Create edges from relationships
  const edges = (relationships || []).map((rel, idx) => ({
    id: `edge-${idx}`,
    source: rel.from_entity,
    target: rel.to_entity,
    label: rel.type,
    type: 'smoothstep',
    animated: true,
    style: { stroke: '#475569', strokeWidth: 1.5 },
    labelStyle: { fontSize: 9, fill: '#94a3b8' },
    labelBgStyle: { fill: '#111827', fillOpacity: 0.9 },
    labelBgPadding: [4, 2],
    labelBgBorderRadius: 3,
  }));

  return { nodes, edges };
}

/* ─── ERD Diagram Component ───────────────────────────────────── */
function ERDDiagram({ model }) {
  const { initialNodes, initialEdges } = useMemo(() => {
    if (!model?.entities) return { initialNodes: [], initialEdges: [] };
    const { nodes, edges } = computeLayout(model.entities, model.relationships);
    return { initialNodes: nodes, initialEdges: edges };
  }, [model]);

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    setNodes(initialNodes);
    setEdges(initialEdges);
  }, [initialNodes, initialEdges, setNodes, setEdges]);

  const miniMapNodeColor = useCallback((node) => {
    const colors = {
      bronze: '#d97706',
      silver: '#64748b',
      gold: '#eab308',
      fact: '#3b82f6',
      dimension: '#8b5cf6',
      hub: '#06b6d4',
      link: '#10b981',
      satellite: '#e879f9',
    };
    return colors[node.data?.layer] || '#64748b';
  }, []);

  if (!model?.entities || model.entities.length === 0) {
    return (
      <div className="card">
        <div className="empty-state">
          <h3>No Entities</h3>
          <p>The generated model contains no entities to display.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="erd-container">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        minZoom={0.2}
        maxZoom={2}
        defaultViewport={{ x: 0, y: 0, zoom: 0.8 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#1e293b" gap={20} size={1} />
        <Controls />
        <MiniMap
          nodeColor={miniMapNodeColor}
          maskColor="rgba(10, 14, 26, 0.8)"
          style={{ bottom: 12, right: 12 }}
        />
      </ReactFlow>
    </div>
  );
}

export default ERDDiagram;
