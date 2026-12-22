import React from 'react';
import { PulseIcon } from './Icons';

export const Observations = ({ observations, suggestions }) => {
  return (
    <div>
      {/* Observations & Suggestions */}
      {((observations && observations.length > 0) || (suggestions && suggestions.length > 0)) && (
        <div className="section-card">
          <div className="section-title-row">
            <div className="section-title">
              <PulseIcon size={20} color="#6B7C70" />
              <span>FinGuard's observation</span>
            </div>
          </div>

          {observations && observations.length > 0 && (
            <div className="observations-box">
              {observations.map((obs, index) => (
                <p key={index} className="obs-text">{obs}</p>
              ))}
            </div>
          )}

          {suggestions && suggestions.length > 0 && (
            <div style={{ marginTop: '1rem' }}>
              <div style={{ fontSize: '0.85rem', fontWeight: '700', color: 'var(--text-muted)', marginBottom: '0.5rem' }}>
                Suggestions
              </div>
              {suggestions.map((sug, index) => (
                <div key={index} className="sug-text">{sug}</div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
