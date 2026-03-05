import React, { useState, useCallback } from 'react';

function PipelinePanel({ model, catalog, schema, volume, savedModelId }) {
  const [pipelineScript, setPipelineScript] = useState(null);
  const [pipelineConfig, setPipelineConfig] = useState(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isDeploying, setIsDeploying] = useState(false);
  const [deployResult, setDeployResult] = useState(null);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [activeView, setActiveView] = useState('script');

  const handleGeneratePipeline = useCallback(async () => {
    setIsGenerating(true);
    setError(null);
    try {
      // Start async generation
      const startRes = await fetch('/api/generate-pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, catalog, schema, volume }),
      });
      const startData = await startRes.json();
      if (!startRes.ok || startData.error) {
        throw new Error(startData.error || 'Failed to start pipeline generation');
      }

      const { job_id } = startData;

      // Poll for completion
      await new Promise((resolve, reject) => {
        const poll = setInterval(async () => {
          try {
            const pollRes = await fetch(`/api/job/${job_id}`);
            const pollData = await pollRes.json();
            if (pollData.status === 'done') {
              clearInterval(poll);
              setPipelineScript(pollData.pipeline_script);
              setPipelineConfig(pollData.pipeline_config);
              // Save pipeline back to DB if this is a saved model
              if (savedModelId) {
                fetch(`/api/models/${savedModelId}/pipeline`, {
                  method: 'PUT',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    pipeline_script: pollData.pipeline_script,
                    pipeline_config: pollData.pipeline_config,
                  }),
                }).catch(() => {}); // best-effort
              }
              resolve();
            } else if (pollData.status === 'error') {
              clearInterval(poll);
              reject(new Error(pollData.error || 'Pipeline generation failed'));
            }
          } catch (e) {
            clearInterval(poll);
            reject(e);
          }
        }, 3000);
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setIsGenerating(false);
    }
  }, [model, catalog, schema, volume, savedModelId]);

  const handleDeploy = useCallback(async () => {
    if (!pipelineScript) return;
    setIsDeploying(true);
    setError(null);
    setDeployResult(null);
    try {
      const startRes = await fetch('/api/deploy-pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pipeline_script: pipelineScript,
          catalog,
          schema,
          volume,
          model_type: model?.model_type || 'medallion',
        }),
      });
      const startData = await startRes.json();
      if (!startRes.ok || startData.error) {
        throw new Error(startData.error || 'Failed to start deploy');
      }

      const { job_id } = startData;

      // Poll for completion
      await new Promise((resolve, reject) => {
        const poll = setInterval(async () => {
          try {
            const pollRes = await fetch(`/api/job/${job_id}`);
            const pollData = await pollRes.json();
            if (pollData.status === 'done') {
              clearInterval(poll);
              setDeployResult(pollData);
              resolve();
            } else if (pollData.status === 'error') {
              clearInterval(poll);
              reject(new Error(pollData.error || 'Deployment failed'));
            }
          } catch (e) {
            clearInterval(poll);
            reject(e);
          }
        }, 2000);
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setIsDeploying(false);
    }
  }, [pipelineScript, catalog, schema, volume, model]);

  const handleCopy = useCallback(async (text) => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      const textArea = document.createElement('textarea');
      textArea.value = text;
      document.body.appendChild(textArea);
      textArea.select();
      document.execCommand('copy');
      document.body.removeChild(textArea);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }, []);

  const handleDownload = useCallback((content, filename) => {
    if (!content) return;
    const blob = new Blob([content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, []);

  // Simple syntax highlighting for Python
  const highlightCode = useCallback((code) => {
    if (!code) return null;
    return code.split('\n').map((line, i) => {
      let highlighted = line;
      if (line.trimStart().startsWith('#')) {
        return <span key={i} style={{ color: '#6b7280' }}>{line}{'\n'}</span>;
      }
      highlighted = highlighted.replace(
        /(["'`])(?:(?=(\\?))\2.)*?\1/g,
        '<span style="color:#a5d6ff">$&</span>'
      );
      const keywords = ['from', 'import', 'as', 'def', 'return', 'if', 'else', 'for', 'in', 'not', 'True', 'False', 'None'];
      keywords.forEach(kw => {
        const regex = new RegExp(`\\b(${kw})\\b`, 'g');
        highlighted = highlighted.replace(regex, `<span style="color:#ff7b72">$1</span>`);
      });
      // Highlight decorators
      highlighted = highlighted.replace(
        /(@dp\.\w+)/g,
        '<span style="color:#d2a8ff">$1</span>'
      );
      return <span key={i} dangerouslySetInnerHTML={{ __html: highlighted + '\n' }} />;
    });
  }, []);

  // Pre-generation state: show the generate button
  if (!pipelineScript) {
    return (
      <div className="pipeline-panel card">
        <div className="card-header">
          <div className="card-title">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
            </svg>
            Lakeflow Declarative Pipeline
          </div>
        </div>

        <div className="pipeline-pregen">
          <div className="pipeline-pregen-icon">
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
            </svg>
          </div>
          <h3>Generate Spark Declarative Pipeline</h3>
          <p>
            Transform your data model into a production-ready Lakeflow pipeline
            with Auto Loader ingestion, serverless compute, and Liquid Clustering.
          </p>
          <div className="pipeline-features">
            <div className="pipeline-feature">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="20 6 9 17 4 12"/>
              </svg>
              Auto Loader (cloudFiles) for incremental ingestion
            </div>
            <div className="pipeline-feature">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="20 6 9 17 4 12"/>
              </svg>
              Modern pyspark.pipelines (dp) API
            </div>
            <div className="pipeline-feature">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="20 6 9 17 4 12"/>
              </svg>
              Serverless compute with Liquid Clustering
            </div>
            <div className="pipeline-feature">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="20 6 9 17 4 12"/>
              </svg>
              Databricks Asset Bundle configuration
            </div>
          </div>

          <button
            className="btn-generate"
            onClick={handleGeneratePipeline}
            disabled={isGenerating}
            style={{ marginTop: 8 }}
          >
            {isGenerating ? (
              <>
                <div className="btn-spinner" />
                Generating Pipeline...
              </>
            ) : (
              <>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
                </svg>
                Generate Pipeline
              </>
            )}
          </button>

          {error && (
            <div className="pipeline-error">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <circle cx="12" cy="12" r="10"/>
                <line x1="15" y1="9" x2="9" y2="15"/>
                <line x1="9" y1="9" x2="15" y2="15"/>
              </svg>
              {error}
            </div>
          )}
        </div>
      </div>
    );
  }

  // Post-generation: show the pipeline code and deploy button
  const currentCode = activeView === 'script' ? pipelineScript : pipelineConfig;
  const currentFilename = activeView === 'script' ? 'pipeline.py' : 'pipeline.yml';

  return (
    <div className="pipeline-panel card">
      <div className="script-header">
        <div className="card-title">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
          </svg>
          Lakeflow Declarative Pipeline
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button className={`btn-copy ${copied ? 'copied' : ''}`} onClick={() => handleCopy(currentCode)}>
            {copied ? (
              <>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <polyline points="20 6 9 17 4 12"/>
                </svg>
                Copied!
              </>
            ) : (
              <>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
                </svg>
                Copy
              </>
            )}
          </button>
          <button className="btn-copy" onClick={() => handleDownload(currentCode, currentFilename)}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
              <polyline points="7 10 12 15 17 10"/>
              <line x1="12" y1="15" x2="12" y2="3"/>
            </svg>
            Download
          </button>
          <button
            className={`btn-deploy ${isDeploying ? 'deploying' : ''} ${deployResult ? 'deployed' : ''}`}
            onClick={handleDeploy}
            disabled={isDeploying || !!deployResult}
          >
            {isDeploying ? (
              <>
                <div className="btn-spinner" />
                Deploying...
              </>
            ) : deployResult ? (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <polyline points="20 6 9 17 4 12"/>
                </svg>
                Deployed
              </>
            ) : (
              <>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M22 2L11 13"/>
                  <path d="M22 2L15 22l-4-9-9-4z"/>
                </svg>
                Deploy to Workspace
              </>
            )}
          </button>
        </div>
      </div>

      {/* Deploy result banner */}
      {deployResult && (
        <div className="pipeline-deploy-success">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/>
            <polyline points="22 4 12 14.01 9 11.01"/>
          </svg>
          <div>
            <div style={{ fontWeight: 600, marginBottom: 2 }}>Pipeline deployed successfully</div>
            <div style={{ fontSize: 12, opacity: 0.85 }}>
              Pipeline ID: <code>{deployResult.pipeline_id}</code>
              {deployResult.script_path && (
                <span> &middot; Script: <code>{deployResult.script_path}</code></span>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Error banner */}
      {error && (
        <div className="pipeline-error" style={{ marginBottom: 12 }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <circle cx="12" cy="12" r="10"/>
            <line x1="15" y1="9" x2="9" y2="15"/>
            <line x1="9" y1="9" x2="15" y2="15"/>
          </svg>
          {error}
        </div>
      )}

      {/* Script / Config toggle */}
      <div className="pipeline-view-toggle">
        <button
          className={`pipeline-view-btn ${activeView === 'script' ? 'active' : ''}`}
          onClick={() => setActiveView('script')}
        >
          pipeline.py
        </button>
        <button
          className={`pipeline-view-btn ${activeView === 'config' ? 'active' : ''}`}
          onClick={() => setActiveView('config')}
        >
          pipeline.yml
        </button>
      </div>

      <div className="script-code">
        <pre>
          <code>
            {activeView === 'script'
              ? highlightCode(pipelineScript)
              : highlightCode(pipelineConfig)
            }
          </code>
        </pre>
      </div>
    </div>
  );
}

export default PipelinePanel;
