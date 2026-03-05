import React, { useState, useEffect, useCallback } from 'react';

function formatBytes(bytes) {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
}

function getFileTypeBadge(name) {
  if (!name) return null;
  const ext = name.split('.').pop().toUpperCase();
  const knownTypes = ['CSV', 'JSON', 'PARQUET', 'ORC', 'AVRO', 'DELTA', 'TXT', 'JSONL', 'TSV'];
  return knownTypes.includes(ext) ? ext : null;
}

function VolumeBrowser({ onVolumeSelected }) {
  const [catalogs, setCatalogs] = useState([]);
  const [schemas, setSchemas] = useState([]);
  const [volumes, setVolumes] = useState([]);
  const [dirs, setDirs] = useState([]);
  const [files, setFiles] = useState([]);

  const [pickedCatalog, setPickedCatalog] = useState('');
  const [pickedSchema, setPickedSchema] = useState('');
  const [pickedVolume, setPickedVolume] = useState('');
  const [pickedDir, setPickedDir] = useState('');

  const [loadingCatalogs, setLoadingCatalogs] = useState(true);
  const [loadingSchemas, setLoadingSchemas] = useState(false);
  const [loadingVolumes, setLoadingVolumes] = useState(false);
  const [loadingFiles, setLoadingFiles] = useState(false);

  // Load catalogs on mount
  useEffect(() => {
    setLoadingCatalogs(true);
    fetch('/api/catalogs')
      .then(r => r.json())
      .then(data => setCatalogs(data.catalogs || []))
      .catch(() => setCatalogs([]))
      .finally(() => setLoadingCatalogs(false));
  }, []);

  const handleCatalogChange = useCallback((val) => {
    setPickedCatalog(val);
    setPickedSchema('');
    setPickedVolume('');
    setPickedDir('');
    setSchemas([]);
    setVolumes([]);
    setDirs([]);
    setFiles([]);
    if (!val) return;
    setLoadingSchemas(true);
    fetch(`/api/catalogs/${encodeURIComponent(val)}/schemas`)
      .then(r => r.json())
      .then(data => setSchemas(data.schemas || []))
      .catch(() => setSchemas([]))
      .finally(() => setLoadingSchemas(false));
  }, []);

  const handleSchemaChange = useCallback((val) => {
    setPickedSchema(val);
    setPickedVolume('');
    setPickedDir('');
    setVolumes([]);
    setDirs([]);
    setFiles([]);
    if (!val || !pickedCatalog) return;
    setLoadingVolumes(true);
    fetch(`/api/catalogs/${encodeURIComponent(pickedCatalog)}/schemas/${encodeURIComponent(val)}/volumes`)
      .then(r => r.json())
      .then(data => setVolumes(data.volumes || []))
      .catch(() => setVolumes([]))
      .finally(() => setLoadingVolumes(false));
  }, [pickedCatalog]);

  const handleVolumeChange = useCallback((vol) => {
    setPickedVolume(vol);
    setPickedDir('');
    setDirs([]);
    setFiles([]);
    if (!vol || !pickedCatalog || !pickedSchema) return;
    const path = `/Volumes/${pickedCatalog}/${pickedSchema}/${vol}`;
    setLoadingFiles(true);
    fetch(`/api/files?path=${encodeURIComponent(path)}`)
      .then(r => r.json())
      .then(data => {
        const items = data.files || [];
        setDirs(items.filter(f => f.is_directory || f.is_dir));
        setFiles(items.filter(f => !f.is_directory && !f.is_dir));
      })
      .catch(() => { setDirs([]); setFiles([]); })
      .finally(() => setLoadingFiles(false));
  }, [pickedCatalog, pickedSchema]);

  const handleDirChange = useCallback((dirPath) => {
    setPickedDir(dirPath);
    setFiles([]);
    const fetchPath = dirPath || (pickedVolume
      ? `/Volumes/${pickedCatalog}/${pickedSchema}/${pickedVolume}`
      : null);
    if (!fetchPath) return;
    setLoadingFiles(true);
    fetch(`/api/files?path=${encodeURIComponent(fetchPath)}`)
      .then(r => r.json())
      .then(data => setFiles((data.files || []).filter(f => !f.is_directory && !f.is_dir)))
      .catch(() => setFiles([]))
      .finally(() => setLoadingFiles(false));
  }, [pickedCatalog, pickedSchema, pickedVolume]);

  const handleApply = useCallback(() => {
    if (pickedCatalog && pickedSchema && pickedVolume) {
      onVolumeSelected(pickedCatalog, pickedSchema, pickedVolume, pickedDir || null);
    }
  }, [pickedCatalog, pickedSchema, pickedVolume, pickedDir, onVolumeSelected]);

  const volumePath = pickedCatalog && pickedSchema && pickedVolume
    ? `/Volumes/${pickedCatalog}/${pickedSchema}/${pickedVolume}${pickedDir ? `/${pickedDir.split('/').pop()}` : ''}`
    : null;

  const canApply = !!(pickedCatalog && pickedSchema && pickedVolume);

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <ellipse cx="12" cy="5" rx="9" ry="3"/>
            <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
            <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
          </svg>
          Select Volume Path
        </div>
      </div>

      <div className="path-picker">
        {/* Catalog */}
        <div className="path-picker-row">
          <label className="path-picker-label">
            <span className="path-picker-label-icon catalog">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"/>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
              </svg>
            </span>
            Catalog
          </label>
          <select
            className="path-picker-select"
            value={pickedCatalog}
            onChange={e => handleCatalogChange(e.target.value)}
            disabled={loadingCatalogs}
          >
            <option value="">{loadingCatalogs ? 'Loading…' : '— select catalog —'}</option>
            {catalogs.map(c => (
              <option key={c.name} value={c.name}>{c.name}</option>
            ))}
          </select>
        </div>

        {/* Schema */}
        <div className="path-picker-row">
          <label className="path-picker-label">
            <span className="path-picker-label-icon schema">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
              </svg>
            </span>
            Schema
          </label>
          <select
            className="path-picker-select"
            value={pickedSchema}
            onChange={e => handleSchemaChange(e.target.value)}
            disabled={!pickedCatalog || loadingSchemas}
          >
            <option value="">{loadingSchemas ? 'Loading…' : !pickedCatalog ? '— select catalog first —' : '— select schema —'}</option>
            {schemas.map(s => (
              <option key={s.name} value={s.name}>{s.name}</option>
            ))}
          </select>
        </div>

        {/* Volume */}
        <div className="path-picker-row">
          <label className="path-picker-label">
            <span className="path-picker-label-icon volume">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>
              </svg>
            </span>
            Volume
          </label>
          <select
            className="path-picker-select"
            value={pickedVolume}
            onChange={e => handleVolumeChange(e.target.value)}
            disabled={!pickedSchema || loadingVolumes}
          >
            <option value="">{loadingVolumes ? 'Loading…' : !pickedSchema ? '— select schema first —' : '— select volume —'}</option>
            {volumes.map(v => (
              <option key={v.name} value={v.name}>{v.name}</option>
            ))}
          </select>
        </div>

        {/* Directory (optional) */}
        {pickedVolume && dirs.length > 0 && (
          <div className="path-picker-row">
            <label className="path-picker-label">
              <span className="path-picker-label-icon folder">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
                </svg>
              </span>
              Directory
              <span className="path-picker-optional">optional</span>
            </label>
            <select
              className="path-picker-select"
              value={pickedDir}
              onChange={e => handleDirChange(e.target.value)}
            >
              <option value="">— volume root —</option>
              {dirs.map((d, i) => {
                const name = d.name || d.path?.split('/').pop() || d.path || '';
                const val = d.path || name;
                return <option key={i} value={val}>{name}</option>;
              })}
            </select>
          </div>
        )}

        {/* Current path display */}
        {volumePath && (
          <div className="path-picker-path">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ flexShrink: 0, color: 'var(--accent-blue)' }}>
              <polyline points="9 18 15 12 9 6"/>
            </svg>
            <span className="path-picker-path-text">{volumePath}</span>
          </div>
        )}

        {/* Files preview */}
        {pickedVolume && !loadingFiles && files.length > 0 && (
          <div className="path-picker-files">
            <div className="path-picker-files-header">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                <polyline points="14 2 14 8 20 8"/>
              </svg>
              {files.length} file{files.length !== 1 ? 's' : ''}
            </div>
            <div className="path-picker-files-list">
              {files.slice(0, 12).map((f, i) => {
                const name = f.name || f.path?.split('/').pop() || '';
                const badge = getFileTypeBadge(name);
                return (
                  <div key={i} className="path-picker-file-item">
                    <span className="path-picker-file-name">{name}</span>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      {badge && <span className="layer-badge" style={{ fontSize: 9, padding: '1px 5px' }}>{badge}</span>}
                      <span className="path-picker-file-size">{formatBytes(f.file_size || f.size)}</span>
                    </span>
                  </div>
                );
              })}
              {files.length > 12 && (
                <div className="path-picker-file-item" style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>
                  +{files.length - 12} more files…
                </div>
              )}
            </div>
          </div>
        )}

        {pickedVolume && loadingFiles && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 0', color: 'var(--text-muted)', fontSize: 12 }}>
            <div className="loading-spinner" style={{ width: 16, height: 16, marginBottom: 0 }} />
            Loading files…
          </div>
        )}

        {/* Action button */}
        <div className="path-picker-actions">
          <button
            className="btn-primary"
            onClick={handleApply}
            disabled={!canApply}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <polyline points="20 6 9 17 4 12"/>
            </svg>
            Use this Volume
          </button>
        </div>
      </div>
    </div>
  );
}

export default VolumeBrowser;
