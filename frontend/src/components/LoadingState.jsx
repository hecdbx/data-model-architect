import React from 'react';

const LOADING_STEPS = [
  { id: 1, label: 'Scanning volume files...' },
  { id: 2, label: 'Reading file schemas and samples...' },
  { id: 3, label: 'AI is analyzing data patterns...' },
  { id: 4, label: 'Generating data model...' },
  { id: 5, label: 'Building creation script...' },
];

function LoadingState({ currentStep, modelType }) {
  const modelLabel = {
    medallion: 'Medallion Architecture',
    star_schema: 'Star Schema (Kimball)',
    data_vault: 'Data Vault 2.0',
  }[modelType] || modelType;

  return (
    <div className="card">
      <div className="loading-overlay">
        <div className="loading-spinner" />
        <div className="loading-text">Generating {modelLabel}</div>
        <div className="loading-subtext">
          Claude 4.6 Opus is analyzing your data and designing the optimal model structure. This may take a minute...
        </div>
        
        <div className="loading-steps">
          {LOADING_STEPS.map((step) => (
            <div
              key={step.id}
              className={`loading-step ${
                step.id === currentStep ? 'active' :
                step.id < currentStep ? 'done' : ''
              }`}
            >
              <span className="loading-step-icon">
                {step.id < currentStep ? '✓' : step.id === currentStep ? '◉' : '○'}
              </span>
              {step.label}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default LoadingState;
