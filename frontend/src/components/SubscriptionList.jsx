import React from 'react';
import { LoopIcon } from './Icons';

export const SubscriptionList = ({ subscriptions }) => {
  if (!subscriptions || subscriptions.length === 0) return null;

  return (
    <div className="section-card">
      <div className="section-title-row">
        <div className="section-title">
          <LoopIcon size={20} color="#1A1D2E" />
          <span>Recurring subscriptions</span>
        </div>
      </div>

      <div className="subs-list">
        {subscriptions.map((sub, index) => (
          <div key={index} className="sub-item">
            <span className="sub-name">{sub.name}</span>
            <span className="sub-amount">{sub.display || sub.amount_formatted}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
