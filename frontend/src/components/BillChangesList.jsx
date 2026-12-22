import React from 'react';
import { RisingLineIcon } from './Icons';

export const BillChangesList = ({ billChanges }) => {
  if (!billChanges || billChanges.length === 0) return null;

  return (
    <div className="section-card">
      <div className="section-title-row">
        <div className="section-title">
          <RisingLineIcon size={20} color="#D95D39" />
          <span>Bill changes</span>
        </div>
      </div>

      <div className="bill-changes-list">
        {billChanges.map((bill, index) => (
          <div key={index} className="bill-change-item">
            <div>
              <div className="bill-name">
                {bill.name}
                {bill.comparison_label && (
                  <span style={{ fontWeight: 500, fontSize: '0.82rem', color: 'var(--text-muted)', marginLeft: '0.45rem' }}>
                    ({bill.comparison_label})
                  </span>
                )}
              </div>
              <div className="bill-amounts-range">
                {bill.status === 'No historical record'
                  ? `Current bill: ${bill.current_formatted}`
                  : `${bill.previous_formatted} → ${bill.current_formatted}`}
              </div>
            </div>

            <div className="bill-diff-group">
              {bill.status === 'No historical record' ? (
                <span className="bill-history-badge">No history</span>
              ) : (
                <div className="bill-diff-badge">
                  {bill.difference_formatted} ({bill.percentage_formatted})
                </div>
              )}
              {bill.flag && (
                <span className="bill-flag">{bill.flag}</span>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
