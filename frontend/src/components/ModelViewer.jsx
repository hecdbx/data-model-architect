import React, { useState, useCallback, useMemo } from 'react';
import ERDDiagram from './ERDDiagram';
import ScriptPanel from './ScriptPanel';
import PipelinePanel from './PipelinePanel';

function ModelViewer({ model, onReset, catalog, schema, volume, savedModelId }) {
  const [activeTab, setActiveTab] = useState('diagram');
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [currentModelId, setCurrentModelId] = useState(savedModelId || null);

  const entityCount = model?.entities?.length || 0;
  const relationshipCount = model?.relationships?.length || 0;
  const columnCount = useMemo(() => {
    return (model?.entities || []).reduce(
      (sum, e) => sum + (e.columns?.length || 0), 0
    );
  }, [model]);

  const modelTypeLabel = {
    medallion: 'Medallion Architecture',
    star_schema: 'Star Schema (Kimball)',
    data_vault: 'Data Vault 2.0',
  }[model?.model_type] || model?.model_type || 'Unknown';

  const handleSave = useCallback(async () => {
    const defaultName = `${volume || 'model'}_${model?.model_type || 'model'}_${new Date().toISOString().slice(0, 10)}`;
    const name = window.prompt('Model name:', defaultName);
    if (!name) return;

    setSaving(true);
    setSaveError(null);
    setSaveSuccess(false);
    try {
      const res = await fetch('/api/models', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, model, catalog, schema, volume }),
      });
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      setCurrentModelId(data.id);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err) {
      setSaveError(err.message);
      setTimeout(() => setSaveError(null), 5000);
    } finally {
      setSaving(false);
    }
  }, [model, catalog, schema, volume]);

  const getLayerColor = useCallback((layer) => {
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
    return colors[layer] || '#64748b';
  }, []);

  return (
    <div className="model-viewer">
      {/* Model Header */}
      <div className="model-header">
        <div className="model-header-info">
          <h2>{modelTypeLabel}</h2>
          <p>{model?.description || 'AI-generated data model'}</p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 20 }}>
          <div className="model-stats">
            <div className="model-stat">
              <div className="model-stat-value">{entityCount}</div>
              <div className="model-stat-label">Tables</div>
            </div>
            <div className="model-stat">
              <div className="model-stat-value">{columnCount}</div>
              <div className="model-stat-label">Columns</div>
            </div>
            <div className="model-stat">
              <div className="model-stat-value">{relationshipCount}</div>
              <div className="model-stat-label">Relations</div>
            </div>
          </div>
          <button
            className={`btn-save ${saveSuccess ? 'saved' : ''}`}
            onClick={handleSave}
            disabled={saving || saveSuccess}
          >
            {saving ? (
              <>
                <div className="btn-spinner" style={{ width: 14, height: 14 }} />
                Saving...
              </>
            ) : saveSuccess ? (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <polyline points="20 6 9 17 4 12"/>
                </svg>
                Saved
              </>
            ) : (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
                  <polyline points="17 21 17 13 7 13 7 21"/>
                  <polyline points="7 3 7 8 15 8"/>
                </svg>
                {currentModelId ? 'Save Again' : 'Save Model'}
              </>
            )}
          </button>
          <button className="btn-secondary" onClick={onReset}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="1 4 1 10 7 10"/>
              <path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>
            </svg>
            New Model
          </button>
        </div>
      </div>

      {/* Save error */}
      {saveError && (
        <div className="pipeline-error" style={{ marginBottom: 0 }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10"/>
            <line x1="15" y1="9" x2="9" y2="15"/>
            <line x1="9" y1="9" x2="15" y2="15"/>
          </svg>
          Failed to save: {saveError}
        </div>
      )}

      {/* Tabs */}
      <div className="tabs">
        <button
          className={`tab ${activeTab === 'diagram' ? 'active' : ''}`}
          onClick={() => setActiveTab('diagram')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <rect x="3" y="3" width="7" height="7"/>
            <rect x="14" y="3" width="7" height="7"/>
            <rect x="14" y="14" width="7" height="7"/>
            <rect x="3" y="14" width="7" height="7"/>
          </svg>
          Entity Diagram
        </button>
        <button
          className={`tab ${activeTab === 'tables' ? 'active' : ''}`}
          onClick={() => setActiveTab('tables')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M12 2L2 7l10 5 10-5-10-5z"/>
            <path d="M2 17l10 5 10-5"/>
            <path d="M2 12l10 5 10-5"/>
          </svg>
          Table Details
        </button>
        <button
          className={`tab ${activeTab === 'relationships' ? 'active' : ''}`}
          onClick={() => setActiveTab('relationships')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <line x1="6" y1="3" x2="6" y2="15"/>
            <circle cx="18" cy="6" r="3"/>
            <circle cx="6" cy="18" r="3"/>
            <path d="M18 9a9 9 0 0 1-9 9"/>
          </svg>
          Relationships
        </button>
        <button
          className={`tab ${activeTab === 'analysis' ? 'active' : ''}`}
          onClick={() => setActiveTab('analysis')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="11" cy="11" r="8"/>
            <line x1="21" y1="21" x2="16.65" y2="16.65"/>
          </svg>
          Source Analysis
        </button>
        <button
          className={`tab ${activeTab === 'lineage' ? 'active' : ''}`}
          onClick={() => setActiveTab('lineage')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
          </svg>
          Lineage
        </button>
        <button
          className={`tab ${activeTab === 'script' ? 'active' : ''}`}
          onClick={() => setActiveTab('script')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="16 18 22 12 16 6"/>
            <polyline points="8 6 2 12 8 18"/>
          </svg>
          Python Script
        </button>
        <button
          className={`tab ${activeTab === 'pipeline' ? 'active' : ''}`}
          onClick={() => setActiveTab('pipeline')}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
          </svg>
          Pipeline
        </button>
      </div>

      {/* Tab Content */}
      <div className="fade-in">
        {activeTab === 'diagram' && (
          <ERDDiagram model={model} />
        )}

        {activeTab === 'tables' && (
          <div className="table-list">
            {(model?.entities || []).map((entity) => (
              <div key={entity.name} className="table-card">
                <div className={`table-card-header ${entity.layer}`}>
                  <span>{entity.name}</span>
                  <span className="layer-badge">{entity.layer}</span>
                </div>
                {entity.description && (
                  <div className="table-card-desc">{entity.description}</div>
                )}
                <div className="table-card-body">
                  {(entity.columns || []).map((col, idx) => (
                    <div key={idx} className="table-col-row">
                      <div style={{ display: 'flex', gap: 4 }}>
                        {col.is_primary_key && (
                          <span className="col-badge pk" title="Primary Key">PK</span>
                        )}
                        {col.is_foreign_key && (
                          <span className="col-badge fk" title="Foreign Key">FK</span>
                        )}
                        {!col.is_primary_key && !col.is_foreign_key && (
                          <span style={{ width: 16 }} />
                        )}
                      </div>
                      <span className="table-col-name">{col.name}</span>
                      <span className="table-col-type">{col.type}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'relationships' && (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <line x1="6" y1="3" x2="6" y2="15"/>
                  <circle cx="18" cy="6" r="3"/>
                  <circle cx="6" cy="18" r="3"/>
                  <path d="M18 9a9 9 0 0 1-9 9"/>
                </svg>
                Relationships ({relationshipCount})
              </div>
            </div>
            <div className="relationships-list">
              {(model?.relationships || []).map((rel, idx) => (
                <div key={idx} className="relationship-item">
                  <span className="relationship-from">{rel.from_entity}</span>
                  <span className="relationship-arrow">→</span>
                  <span className="relationship-to">{rel.to_entity}</span>
                  <span className="relationship-type">{rel.type}</span>
                  <span className="relationship-desc">{rel.description}</span>
                </div>
              ))}
              {(!model?.relationships || model.relationships.length === 0) && (
                <div className="empty-state" style={{ padding: '30px' }}>
                  <p>No relationships defined in this model.</p>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'analysis' && (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <circle cx="11" cy="11" r="8"/>
                  <line x1="21" y1="21" x2="16.65" y2="16.65"/>
                </svg>
                Source Analysis
              </div>
            </div>
            {model?.source_analysis ? (
              <div style={{ padding: '0 4px' }}>
                <div className="model-stats" style={{ marginBottom: 24 }}>
                  {model.source_analysis.total_columns != null && (
                    <div className="model-stat">
                      <div className="model-stat-value">{model.source_analysis.total_columns}</div>
                      <div className="model-stat-label">Total Columns</div>
                    </div>
                  )}
                  {model.source_analysis.total_estimated_rows != null && (
                    <div className="model-stat">
                      <div className="model-stat-value">{model.source_analysis.total_estimated_rows?.toLocaleString()}</div>
                      <div className="model-stat-label">Est. Rows</div>
                    </div>
                  )}
                  {model.source_analysis.files_analyzed?.length != null && (
                    <div className="model-stat">
                      <div className="model-stat-value">{model.source_analysis.files_analyzed.length}</div>
                      <div className="model-stat-label">Files Analyzed</div>
                    </div>
                  )}
                </div>

                {model.source_analysis.files_analyzed?.length > 0 && (
                  <div style={{ marginBottom: 20 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Files Analyzed</div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {model.source_analysis.files_analyzed.map((file, idx) => (
                        <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 10px', background: 'var(--surface-2)', borderRadius: 6, fontSize: 13 }}>
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ color: 'var(--text-muted)', flexShrink: 0 }}>
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                            <polyline points="14 2 14 8 20 8"/>
                          </svg>
                          <span style={{ color: 'var(--text-primary)', fontFamily: 'monospace' }}>{file}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {model.source_analysis.data_domains?.length > 0 && (
                  <div style={{ marginBottom: 20 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Data Domains</div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      {model.source_analysis.data_domains.map((domain, idx) => (
                        <span key={idx} className="layer-badge" style={{ fontSize: 12 }}>{domain}</span>
                      ))}
                    </div>
                  </div>
                )}

                {model.source_analysis.key_observations?.length > 0 && (
                  <div style={{ marginBottom: 8 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Key Observations</div>
                    <ul style={{ margin: 0, paddingLeft: 20, display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {model.source_analysis.key_observations.map((obs, idx) => (
                        <li key={idx} style={{ fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.5 }}>{obs}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="empty-state" style={{ padding: '30px' }}>
                <p>No source analysis data available for this model.</p>
              </div>
            )}
          </div>
        )}

        {activeTab === 'lineage' && (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
                </svg>
                Data Lineage
              </div>
            </div>
            {model?.lineage?.length > 0 ? (
              <div className="relationships-list">
                {model.lineage.map((item, idx) => (
                  <div key={idx} className="relationship-item" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%' }}>
                      <span className="relationship-from">{item.source}</span>
                      <span className="relationship-arrow">→</span>
                      <span className="relationship-to">{item.target}</span>
                    </div>
                    {item.transformation && (
                      <span className="relationship-desc" style={{ marginLeft: 0 }}>{item.transformation}</span>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-state" style={{ padding: '30px' }}>
                <p>No lineage data available for this model.</p>
              </div>
            )}
          </div>
        )}

        {activeTab === 'script' && (
          <ScriptPanel script={model?.creation_script} />
        )}

        {activeTab === 'pipeline' && (
          <PipelinePanel
            model={model}
            catalog={catalog}
            schema={schema}
            volume={volume}
            savedModelId={currentModelId}
          />
        )}
      </div>
    </div>
  );
}

export default ModelViewer;
