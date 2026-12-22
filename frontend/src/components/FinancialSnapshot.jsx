import React from 'react';

export const FinancialSnapshot = ({ snapshot }) => {
  if (!snapshot) return null;

  return (
    <div className="snapshot-grid">
      <div className="snapshot-card">
        <div className="snapshot-label">Monthly recurring</div>
        <div className="snapshot-value">{snapshot.monthly_recurring_formatted}</div>
      </div>

      <div className="snapshot-card">
        <div className="snapshot-label">Subscriptions</div>
        <div className="snapshot-value">{snapshot.subscriptions_count}</div>
      </div>

      <div className="snapshot-card">
        <div className="snapshot-label">Changes detected</div>
        <div className="snapshot-value accent">{snapshot.changes_detected_count}</div>
      </div>
    </div>
  );
};
