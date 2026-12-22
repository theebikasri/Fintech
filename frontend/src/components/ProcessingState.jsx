import React from 'react';
import { PulseIcon } from './Icons';
import { buildFriendlyProgressSteps, getLatestFriendlyMessage } from '../utils/progressMessages';

export const ProcessingState = ({ events = [], title = 'Analyzing your expenses' }) => {
  const steps = buildFriendlyProgressSteps(events, 'analysis');
  const activeMessage = getLatestFriendlyMessage(events, 'analysis', 'Reading your expenses and bills...');

  return (
    <div className="processing-card" role="status" aria-live="polite">
      <div className="processing-title processing-title-row">
        <span className="progress-spinner" aria-hidden="true" />
        <PulseIcon size={20} color="#D95D39" />
        <span>{title}</span>
      </div>

      <p className="processing-detail">{activeMessage}</p>

      {steps.length > 0 && (
        <div className="steps-list processing-steps-compact">
          {steps.map((step) => (
            <div
              key={step.label}
              className={`step-item ${
                step.status === 'running'
                  ? 'active'
                  : step.status === 'completed'
                  ? 'completed'
                  : ''
              }`}
            >
              <span className="step-indicator" aria-hidden="true">
                {step.status === 'completed' ? '✓' : step.status === 'failed' ? '!' : '•'}
              </span>
              <span>{step.label}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
