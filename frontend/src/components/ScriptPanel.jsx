import React, { useState, useCallback } from 'react';

function ScriptPanel({ script }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = useCallback(async () => {
    if (!script) return;
    try {
      await navigator.clipboard.writeText(script);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback for older browsers
      const textArea = document.createElement('textarea');
      textArea.value = script;
      document.body.appendChild(textArea);
      textArea.select();
      document.execCommand('copy');
      document.body.removeChild(textArea);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }, [script]);

  const handleDownload = useCallback(() => {
    if (!script) return;
    const blob = new Blob([script], { type: 'text/x-python' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'create_data_model.py';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, [script]);

  if (!script) {
    return (
      <div className="card">
        <div className="empty-state">
          <h3>No Script Generated</h3>
          <p>The creation script will appear here after model generation.</p>
        </div>
      </div>
    );
  }

  // Simple syntax highlighting for Python
  const highlightedLines = script.split('\n').map((line, i) => {
    let highlighted = line;
    
    // Comments
    if (line.trimStart().startsWith('#')) {
      return <span key={i} style={{ color: '#6b7280' }}>{line}{'\n'}</span>;
    }
    
    // Strings
    highlighted = highlighted.replace(
      /(["'`])(?:(?=(\\?))\2.)*?\1/g,
      '<span style="color:#a5d6ff">$&</span>'
    );
    
    // Keywords
    const keywords = ['from', 'import', 'try', 'except', 'as', 'for', 'in', 'if', 'else', 'def', 'class', 'return', 'print', 'not'];
    keywords.forEach(kw => {
      const regex = new RegExp(`\\b(${kw})\\b`, 'g');
      highlighted = highlighted.replace(regex, `<span style="color:#ff7b72">$1</span>`);
    });

    return (
      <span key={i} dangerouslySetInnerHTML={{ __html: highlighted + '\n' }} />
    );
  });

  return (
    <div className="script-panel card">
      <div className="script-header">
        <div className="card-title">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="16 18 22 12 16 6"/>
            <polyline points="8 6 2 12 8 18"/>
          </svg>
          Unity Catalog Creation Script
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className={`btn-copy ${copied ? 'copied' : ''}`} onClick={handleCopy}>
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
          <button className="btn-copy" onClick={handleDownload}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
              <polyline points="7 10 12 15 17 10"/>
              <line x1="12" y1="15" x2="12" y2="3"/>
            </svg>
            Download
          </button>
        </div>
      </div>
      
      <div className="script-code">
        <pre>
          <code>{highlightedLines}</code>
        </pre>
      </div>
    </div>
  );
}

export default ScriptPanel;
