import React from 'react';

const MODEL_TYPES = [
  {
    id: 'medallion',
    name: 'Medallion Architecture',
    icon: '🥇',
    description: 'Bronze → Silver → Gold layered architecture. Progressive data refinement from raw ingestion to business-ready analytics.',
  },
  {
    id: 'star_schema',
    name: 'Star Schema (Kimball)',
    icon: '⭐',
    description: 'Fact and dimension tables optimized for analytical queries. Includes date dimensions and surrogate keys.',
  },
  {
    id: 'data_vault',
    name: 'Data Vault 2.0',
    icon: '🏛️',
    description: 'Hub, Link, and Satellite tables for scalable, auditable data warehousing with full historization.',
  },
];

function ModelTypeSelector({ selected, onSelect }) {
  return (
    <div>
      <div className="card" style={{ marginBottom: 24 }}>
        <div className="card-header">
          <div className="card-title">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
              <line x1="3" y1="9" x2="21" y2="9"/>
              <line x1="9" y1="21" x2="9" y2="9"/>
            </svg>
            Choose Modeling Pattern
          </div>
        </div>
        
        <div className="model-type-grid">
          {MODEL_TYPES.map((type) => (
            <div
              key={type.id}
              className={`model-type-card ${selected === type.id ? 'selected' : ''}`}
              onClick={() => onSelect(type.id)}
            >
              <div className="model-type-icon">{type.icon}</div>
              <div className="model-type-name">{type.name}</div>
              <div className="model-type-desc">{type.description}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default ModelTypeSelector;
