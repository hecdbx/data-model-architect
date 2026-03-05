import React from 'react';

function Header() {
  return (
    <header className="header">
      <div className="header-left">
        <div className="header-logo">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 2L2 7l10 5 10-5-10-5z"/>
            <path d="M2 17l10 5 10-5"/>
            <path d="M2 12l10 5 10-5"/>
          </svg>
        </div>
        <div>
          <div className="header-title">Data Model Architect</div>
          <div className="header-subtitle">AI-Powered Data Modeling for Databricks</div>
        </div>
      </div>
      <div className="header-right">
        <div className="status-badge">
          <div className="status-dot" />
          Claude Opus 4.6
        </div>
      </div>
    </header>
  );
}

export default Header;
