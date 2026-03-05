import React, { useState, useCallback, useRef } from 'react';
import './App.css';
import Header from './components/Header';
import VolumeBrowser from './components/VolumeBrowser';
import ModelTypeSelector from './components/ModelTypeSelector';
import ModelViewer from './components/ModelViewer';
import LoadingState from './components/LoadingState';
import SavedModels from './components/SavedModels';

const STEPS = [
  { id: 1, label: 'Select Volume' },
  { id: 2, label: 'Choose Model' },
  { id: 3, label: 'View Results' },
];

function App() {
  // Navigation state
  const [currentStep, setCurrentStep] = useState(1);
  const [showSavedModels, setShowSavedModels] = useState(false);

  // Selection state
  const [selectedCatalog, setSelectedCatalog] = useState(null);
  const [selectedSchema, setSelectedSchema] = useState(null);
  const [selectedVolume, setSelectedVolume] = useState(null);
  const [modelType, setModelType] = useState('medallion');

  // Generation state
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedModel, setGeneratedModel] = useState(null);
  const [loadedModelId, setLoadedModelId] = useState(null);
  const [error, setError] = useState(null);
  const [loadingStep, setLoadingStep] = useState(0);

  const handleVolumeSelected = useCallback((catalog, schema, volume) => {
    setSelectedCatalog(catalog);
    setSelectedSchema(schema);
    setSelectedVolume(volume);
    setCurrentStep(2);
    setError(null);
  }, []);

  const pollRef = useRef(null);

  const handleGenerate = useCallback(async () => {
    if (!selectedCatalog || !selectedSchema || !selectedVolume) return;

    setIsGenerating(true);
    setError(null);
    setLoadingStep(1);
    setCurrentStep(3);

    // Progress animation timers
    const t1 = setTimeout(() => setLoadingStep(2), 4000);
    const t2 = setTimeout(() => setLoadingStep(3), 12000);
    const t3 = setTimeout(() => setLoadingStep(4), 25000);

    try {
      // Start async job
      const startRes = await fetch('/api/generate-model', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          catalog: selectedCatalog,
          schema: selectedSchema,
          volume: selectedVolume,
          model_type: modelType,
        }),
      });

      const startData = await startRes.json();
      if (!startRes.ok || startData.error) {
        throw new Error(startData.error || 'Failed to start generation');
      }

      const { job_id } = startData;

      // Poll until done
      await new Promise((resolve, reject) => {
        pollRef.current = setInterval(async () => {
          try {
            const pollRes = await fetch(`/api/job/${job_id}`);
            const pollData = await pollRes.json();

            if (pollData.status === 'done') {
              clearInterval(pollRef.current);
              setGeneratedModel(pollData.model);
              setLoadedModelId(null);
              setLoadingStep(5);
              resolve();
            } else if (pollData.status === 'error') {
              clearInterval(pollRef.current);
              reject(new Error(pollData.error || 'Generation failed'));
            }
            // status === 'running' → keep polling
          } catch (e) {
            clearInterval(pollRef.current);
            reject(e);
          }
        }, 3000); // poll every 3 seconds
      });

    } catch (err) {
      setError(err.message);
      setCurrentStep(2);
    } finally {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      clearInterval(pollRef.current);
      setIsGenerating(false);
    }
  }, [selectedCatalog, selectedSchema, selectedVolume, modelType]);

  const handleReset = useCallback(() => {
    setCurrentStep(1);
    setSelectedCatalog(null);
    setSelectedSchema(null);
    setSelectedVolume(null);
    setModelType('medallion');
    setGeneratedModel(null);
    setLoadedModelId(null);
    setError(null);
    setLoadingStep(0);
    setShowSavedModels(false);
  }, []);

  const handleStepClick = useCallback((stepId) => {
    if (stepId === 3 && !generatedModel) return;
    if (stepId <= currentStep) {
      setCurrentStep(stepId);
    }
  }, [currentStep, generatedModel]);

  const handleLoadModel = useCallback((savedModel) => {
    setSelectedCatalog(savedModel.catalog);
    setSelectedSchema(savedModel.schema_name);
    setSelectedVolume(savedModel.volume);
    setGeneratedModel(savedModel.model_json);
    setLoadedModelId(savedModel.id);
    setModelType(savedModel.model_type || 'medallion');
    setShowSavedModels(false);
    setCurrentStep(3);
    setError(null);
  }, []);

  const volumePath = selectedCatalog && selectedSchema && selectedVolume
    ? `${selectedCatalog}.${selectedSchema}.${selectedVolume}`
    : null;

  // Show saved models view
  if (showSavedModels) {
    return (
      <div className="app">
        <Header />
        <main className="main-content">
          <SavedModels
            onLoadModel={handleLoadModel}
            onBack={() => setShowSavedModels(false)}
          />
        </main>
      </div>
    );
  }

  return (
    <div className="app">
      <Header />

      <main className="main-content">
        {/* Step Navigation */}
        <nav className="steps-nav">
          {STEPS.map((step, idx) => (
            <React.Fragment key={step.id}>
              {idx > 0 && (
                <div className={`step-connector ${step.id <= currentStep ? 'completed' : ''}`} />
              )}
              <div
                className={`step-item ${currentStep === step.id ? 'active' : ''} ${step.id < currentStep ? 'completed' : ''}`}
                onClick={() => handleStepClick(step.id)}
              >
                <div className="step-number">
                  {step.id < currentStep ? '✓' : step.id}
                </div>
                <span className="step-label">{step.label}</span>
              </div>
            </React.Fragment>
          ))}
          {/* Load Saved Model button in nav */}
          <div className="step-connector" style={{ opacity: 0 }} />
          <div
            className="step-item saved-models-nav"
            onClick={() => setShowSavedModels(true)}
          >
            <div className="step-number saved">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
                <polyline points="17 21 17 13 7 13 7 21"/>
                <polyline points="7 3 7 8 15 8"/>
              </svg>
            </div>
            <span className="step-label">Saved Models</span>
          </div>
        </nav>

        {/* Error Banner */}
        {error && (
          <div className="error-banner fade-in">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="10"/>
              <line x1="15" y1="9" x2="9" y2="15"/>
              <line x1="9" y1="9" x2="15" y2="15"/>
            </svg>
            <div className="error-banner-content">
              <div className="error-banner-title">Generation Failed</div>
              <div className="error-banner-message">{error}</div>
            </div>
            <button className="btn-secondary" onClick={() => setError(null)} style={{ marginLeft: 'auto' }}>
              Dismiss
            </button>
          </div>
        )}

        {/* Step 1: Volume Browser */}
        {currentStep === 1 && (
          <div className="fade-in">
            <VolumeBrowser onVolumeSelected={handleVolumeSelected} />
          </div>
        )}

        {/* Step 2: Model Type Selection */}
        {currentStep === 2 && !isGenerating && (
          <div className="slide-up">
            {volumePath && (
              <div className="selection-summary">
                <span className="selection-label">Selected Volume:</span>
                <span className="selection-path">{volumePath}</span>
                <button className="btn-secondary" onClick={() => setCurrentStep(1)} style={{ marginLeft: 'auto', padding: '6px 12px', fontSize: '12px' }}>
                  Change
                </button>
              </div>
            )}

            <ModelTypeSelector
              selected={modelType}
              onSelect={setModelType}
            />

            <div className="generate-section">
              <button
                className="btn-generate"
                onClick={handleGenerate}
                disabled={!selectedVolume}
              >
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>
                </svg>
                Generate Data Model
              </button>
            </div>
          </div>
        )}

        {/* Step 3: Loading or Results */}
        {currentStep === 3 && isGenerating && (
          <LoadingState currentStep={loadingStep} modelType={modelType} />
        )}

        {currentStep === 3 && !isGenerating && generatedModel && (
          <div className="slide-up">
            <ModelViewer
              model={generatedModel}
              onReset={handleReset}
              catalog={selectedCatalog}
              schema={selectedSchema}
              volume={selectedVolume}
              savedModelId={loadedModelId}
            />
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
