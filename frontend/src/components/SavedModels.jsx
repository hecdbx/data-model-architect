import React, { useState, useEffect, useCallback } from 'react';

function SavedModels({ onLoadModel, onBack }) {
  const [models, setModels] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [deleting, setDeleting] = useState(null);

  const fetchModels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/models');
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      setModels(data.models || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchModels(); }, [fetchModels]);

  const handleDelete = useCallback(async (id, name) => {
    if (!window.confirm(`Delete model "${name}"? This cannot be undone.`)) return;
    setDeleting(id);
    try {
      const res = await fetch(`/api/models/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      setModels(prev => prev.filter(m => m.id !== id));
    } catch (err) {
      setError(err.message);
    } finally {
      setDeleting(null);
    }
  }, []);

  const handleLoad = useCallback(async (id) => {
    try {
      const res = await fetch(`/api/models/${id}`);
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      onLoadModel(data);
    } catch (err) {
      setError(err.message);
    }
  }, [onLoadModel]);

  const modelTypeLabels = {
    medallion: 'Medallion',
    star_schema: 'Star Schema',
    data_vault: 'Data Vault',
  };

  const modelTypeColors = {
    medallion: 'var(--accent-blue)',
    star_schema: 'var(--accent-purple)',
    data_vault: 'var(--accent-emerald)',
  };

  if (loading) {
    return (
      <div className="card">
        <div className="loading-overlay" style={{ padding: '60px 20px' }}>
          <div className="loading-spinner" />
          <div className="loading-text">Loading saved models...</div>
        </div>
      </div>
    );
  }

  return (
    <div className="saved-models">
      <div className="saved-models-header">
        <div className="card-title">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
            <polyline points="17 21 17 13 7 13 7 21"/>
            <polyline points="7 3 7 8 15 8"/>
          </svg>
          Saved Models
          <span className="saved-models-count">{models.length}</span>
        </div>
        <button className="btn-secondary" onClick={onBack}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <line x1="19" y1="12" x2="5" y2="12"/>
            <polyline points="12 19 5 12 12 5"/>
          </svg>
          Back
        </button>
      </div>

      {error && (
        <div className="pipeline-error" style={{ marginBottom: 16 }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10"/>
            <line x1="15" y1="9" x2="9" y2="15"/>
            <line x1="9" y1="9" x2="15" y2="15"/>
          </svg>
          {error}
        </div>
      )}

      {models.length === 0 ? (
        <div className="card">
          <div className="empty-state">
            <div className="empty-state-icon">
              <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
                <polyline points="17 21 17 13 7 13 7 21"/>
                <polyline points="7 3 7 8 15 8"/>
              </svg>
            </div>
            <h3>No saved models yet</h3>
            <p>Generate a data model and save it to see it here.</p>
          </div>
        </div>
      ) : (
        <div className="saved-models-grid">
          {models.map((m) => (
            <div key={m.id} className="saved-model-card">
              <div className="saved-model-card-header">
                <div className="saved-model-name">{m.name}</div>
                <span
                  className="saved-model-type-badge"
                  style={{ borderColor: modelTypeColors[m.model_type] || 'var(--border-secondary)', color: modelTypeColors[m.model_type] || 'var(--text-muted)' }}
                >
                  {modelTypeLabels[m.model_type] || m.model_type}
                </span>
              </div>

              <div className="saved-model-meta">
                <span className="saved-model-path">
                  {m.catalog}.{m.schema_name}.{m.volume}
                </span>
                {m.created_at && (
                  <span className="saved-model-date">
                    {new Date(m.created_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}
                  </span>
                )}
              </div>

              {m.description && (
                <div className="saved-model-desc">{m.description}</div>
              )}

              <div className="saved-model-footer">
                <div className="saved-model-tags">
                  {m.has_pipeline && (
                    <span className="saved-model-tag pipeline-tag">Pipeline</span>
                  )}
                </div>
                <div className="saved-model-actions">
                  <button
                    className="btn-secondary saved-model-btn"
                    onClick={() => handleDelete(m.id, m.name)}
                    disabled={deleting === m.id}
                    title="Delete model"
                  >
                    {deleting === m.id ? (
                      <div className="btn-spinner" style={{ width: 14, height: 14 }} />
                    ) : (
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <polyline points="3 6 5 6 21 6"/>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>
                      </svg>
                    )}
                  </button>
                  <button
                    className="btn-primary saved-model-btn"
                    onClick={() => handleLoad(m.id)}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/>
                      <circle cx="12" cy="12" r="3"/>
                    </svg>
                    Load
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default SavedModels;
