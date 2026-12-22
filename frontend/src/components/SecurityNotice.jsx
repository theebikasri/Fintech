import React from 'react';
import { ShieldIcon } from './Icons';

export const SecurityNotice = () => {
  return (
    <div className="security-banner">
      <ShieldIcon size={18} color="#6B7C70" />
      <span>
        <strong>Privacy Note:</strong> FinGuard uses the information you provide for analysis. Do not enter passwords, PINs, OTPs or banking credentials.
      </span>
    </div>
  );
};
