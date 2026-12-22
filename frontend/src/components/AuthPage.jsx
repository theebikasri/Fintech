import React, { useState } from 'react';
import { PulseIcon, EyeIcon, EyeOffIcon, CheckIcon } from './Icons';
import { loginUser, registerUser } from '../services/api';

const PASSWORD_RULES = [
  { id: 'length', label: 'At least 8 characters', test: (v) => v.length >= 8 },
  { id: 'upper', label: 'At least one uppercase letter', test: (v) => /[A-Z]/.test(v) },
  { id: 'lower', label: 'At least one lowercase letter', test: (v) => /[a-z]/.test(v) },
  { id: 'digit', label: 'At least one numerical digit', test: (v) => /[0-9]/.test(v) },
  { id: 'special', label: 'At least one special character', test: (v) => /[^A-Za-z0-9\s]/.test(v) },
];

export const AuthPage = ({ onAuthenticated }) => {
  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError('');
    setPassword('');
    setConfirmPassword('');
    setShowPassword(false);
    setShowConfirmPassword(false);
  };

  const passwordChecks = PASSWORD_RULES.map((rule) => ({
    ...rule,
    met: rule.test(password),
  }));
  const allPasswordRulesMet = passwordChecks.every((rule) => rule.met);
  const confirmEntered = confirmPassword.length > 0;
  const passwordsMatch = confirmEntered && password === confirmPassword;

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');

    const trimmedEmail = email.trim();
    if (mode === 'register') {
      if (name.trim().length < 2) {
        setError('Please enter your name (at least 2 characters).');
        return;
      }
      if (!trimmedEmail) {
        setError('Please enter your email address.');
        return;
      }
      const firstUnmet = passwordChecks.find((rule) => !rule.met);
      if (firstUnmet) {
        setError(`Password requirement not met: ${firstUnmet.label}.`);
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
    } else {
      if (!trimmedEmail || !password) {
        setError('Please enter your email and password.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const res =
        mode === 'register'
          ? await registerUser({
              name: name.trim(),
              email: trimmedEmail,
              password,
              confirmPassword,
            })
          : await loginUser(trimmedEmail, password);

      if (res.success && res.user) {
        onAuthenticated?.(res.user);
      } else {
        setError(res.error || 'Authentication failed. Please try again.');
      }
    } catch (err) {
      setError(err.message || 'Authentication failed. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const isRegister = mode === 'register';

  return (
    <div className="auth-page">
      <div className="auth-shell">
        <div className="auth-brand">
          <div className="brand-logo">
            <div className="brand-icon-wrapper">
              <PulseIcon size={22} color="#FFFFFF" />
            </div>
            <div>
              <span className="brand-name">FinGuard</span>
            </div>
          </div>
        </div>

        <section className="auth-card" aria-label={isRegister ? 'Register' : 'Login'}>
          <div className="auth-header">
            <div className="hero-subtitle">Subscription & Bill Assistant</div>
            <h1 className="auth-title">
              {isRegister ? 'Create your FinGuard account' : 'Sign in to FinGuard'}
            </h1>
            <p className="auth-description">
              {isRegister
                ? 'Register to keep your uploaded bills, expense history, and subscriptions private to your account.'
                : 'Log in with your email and password to access your saved bills and financial insights.'}
            </p>
          </div>

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            {isRegister && (
              <label className="auth-field">
                <span>Full Name</span>
                <input
                  type="text"
                  autoComplete="name"
                  placeholder="Enter your name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </label>
            )}

            <label className="auth-field">
              <span>Email Address</span>
              <input
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>

            <label className="auth-field">
              <span>Password</span>
              <div className="auth-password-wrapper">
                <input
                  type={showPassword ? 'text' : 'password'}
                  autoComplete={isRegister ? 'new-password' : 'current-password'}
                  placeholder={isRegister ? 'Create a strong password' : 'Enter your password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="auth-password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
                </button>
              </div>
              {isRegister && (
                <ul className="auth-password-rules" aria-label="Password requirements">
                  {passwordChecks.map((rule) => (
                    <li
                      key={rule.id}
                      className={`auth-password-rule ${rule.met ? 'is-met' : ''}`}
                    >
                      <span className="auth-rule-indicator" aria-hidden="true">
                        {rule.met ? <CheckIcon size={12} color="#2E7D32" /> : <span className="auth-rule-dot" />}
                      </span>
                      <span>{rule.label}</span>
                    </li>
                  ))}
                </ul>
              )}
            </label>

            {isRegister && (
              <label className="auth-field">
                <span>Confirm Password</span>
                <div className="auth-password-wrapper">
                  <input
                    type={showConfirmPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="Re-enter your password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="auth-password-toggle"
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    aria-pressed={showConfirmPassword}
                  >
                    {showConfirmPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
                  </button>
                </div>
                {confirmEntered && (
                  <div className={`auth-password-match ${passwordsMatch ? 'is-met' : 'is-mismatch'}`}>
                    <span className="auth-rule-indicator" aria-hidden="true">
                      {passwordsMatch ? <CheckIcon size={12} color="#2E7D32" /> : <span className="auth-rule-dot" />}
                    </span>
                    <span>{passwordsMatch ? 'Passwords match' : 'Passwords do not match'}</span>
                  </div>
                )}
              </label>
            )}

            <button
              type="submit"
              className="btn-primary auth-submit-btn"
              disabled={submitting}
            >
              {submitting
                ? isRegister
                  ? 'Creating account...'
                  : 'Logging in...'
                : isRegister
                ? 'Register'
                : 'Login'}
            </button>
          </form>

          <div className="auth-switch">
            {isRegister ? (
              <>
                <span>Already have an account?</span>
                <button
                  type="button"
                  className="auth-switch-link"
                  onClick={() => switchMode('login')}
                >
                  Log in
                </button>
              </>
            ) : (
              <>
                <span>Don&apos;t have an account?</span>
                <button
                  type="button"
                  className="auth-switch-link"
                  onClick={() => switchMode('register')}
                >
                  Register
                </button>
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
