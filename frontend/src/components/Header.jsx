import React from 'react';
import { PulseIcon } from './Icons';

export const Header = ({ user, onLogout }) => {
  return (
    <header className="header-brand">
      <div className="brand-logo">
        <div className="brand-icon-wrapper">
          <PulseIcon size={22} color="#FFFFFF" />
        </div>
        <div>
          <span className="brand-name">FinGuard</span>
          <span className="brand-tag">AI Agent</span>
        </div>
      </div>
      <div className="header-right-group">
        <div className="inr-badge">
          <span className="inr-symbol-dot"></span>
          <span>INR (₹) Only</span>
        </div>
        {user && (
          <div className="header-user-controls">
            <span className="header-user-pill" title={user.email}>
              {user.name}
            </span>
            <button
              type="button"
              className="btn-secondary header-logout-btn"
              onClick={onLogout}
            >
              Logout
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
