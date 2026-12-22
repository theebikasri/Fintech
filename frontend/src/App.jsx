import React, { useEffect, useState } from 'react';
import { Header } from './components/Header';
import { SecurityNotice } from './components/SecurityNotice';
import { ProcessingState } from './components/ProcessingState';
import { FinancialSnapshot } from './components/FinancialSnapshot';
import { SubscriptionList } from './components/SubscriptionList';
import { BillChangesList } from './components/BillChangesList';
import { Observations } from './components/Observations';
import { CancellationModal } from './components/CancellationModal';
import { BillImageManager } from './components/BillImageManager';
import { AuthPage } from './components/AuthPage';
import { analyzeExpenses, getCurrentUser, getUserHistory, logoutUser } from './services/api';
import { PulseIcon } from './components/Icons';

const SAMPLE_INDIAN_DATA = `Netflix ₹649/month
Spotify ₹119/month
Amazon Prime ₹299/month
Electricity ₹1,850 last month
Electricity ₹2,430 this month
Jio recharge ₹799/month
Airtel broadband ₹999/month`;

export function App() {
  const [user, setUser] = useState(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [inputText, setInputText] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [analysisResult, setAnalysisResult] = useState(null);
  const [progressEvents, setProgressEvents] = useState([]);
  const [processingTitle, setProcessingTitle] = useState('Analyzing your expenses');
  const [completionMessage, setCompletionMessage] = useState(null);

  const loadUserSavedAnalysis = async () => {
    try {
      const data = await getUserHistory();
      if (data?.latest_analysis) {
        setAnalysisResult(data.latest_analysis);
        setCompletionMessage('Restored your latest saved financial snapshot.');
      } else {
        setAnalysisResult(null);
        setCompletionMessage(null);
      }
    } catch {
      setAnalysisResult(null);
      setCompletionMessage(null);
    }
  };

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const currentUser = await getCurrentUser();
        if (!active) return;
        setUser(currentUser);
        if (currentUser) {
          await loadUserSavedAnalysis();
        }
      } finally {
        if (active) setCheckingAuth(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const handleAuthenticated = async (loggedInUser) => {
    setInputText('');
    setError(null);
    setProgressEvents([]);
    setAnalysisResult(null);
    setCompletionMessage(null);
    setUser(loggedInUser);
    await loadUserSavedAnalysis();
  };

  const handleLogout = async () => {
    try {
      await logoutUser();
    } catch {
      // Clear local state regardless
    }
    setUser(null);
    setInputText('');
    setError(null);
    setAnalysisResult(null);
    setProgressEvents([]);
    setCompletionMessage(null);
    setLoading(false);
  };

  const recordProgressEvent = (event) => {
    setProgressEvents((current) => {
      const existingIndex = current.findIndex((item) => item.id === event.id);
      if (existingIndex < 0) return [...current, event];
      const updated = [...current];
      updated[existingIndex] = event;
      return updated;
    });
  };

  const handleTrySample = () => {
    setInputText(SAMPLE_INDIAN_DATA);
    setError(null);
  };

  const handleAnalyze = async () => {
    if (!inputText.trim()) {
      setError('Please paste or type your subscriptions and bills first.');
      return;
    }

    setLoading(true);
    setError(null);
    setCompletionMessage(null);
    setAnalysisResult(null);
    setProgressEvents([]);
    setProcessingTitle('Analyzing your expenses');

    try {
      const data = await analyzeExpenses(inputText, recordProgressEvent);
      if (data.success && data.analysis) {
        setAnalysisResult(data.analysis);
        setCompletionMessage('Your financial insights are ready.');
      } else {
        setError(data.error || 'We couldn\'t complete the analysis. Please check your connection and try again.');
      }
    } catch (err) {
      setError(err.message || 'We couldn\'t complete the analysis. Please check your connection and try again.');
    } finally {
      setLoading(false);
    }
  };

  if (checkingAuth) {
    return (
      <div className="auth-page">
        <div className="processing-card auth-loading-card">
          <div className="processing-title processing-title-row">
            <span className="progress-spinner" aria-hidden="true" />
            <span>Loading FinGuard...</span>
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="app-container">
      {/* Header */}
      <Header user={user} onLogout={handleLogout} />

      {/* Hero Header */}
      <section className="hero-section">
        <div className="hero-subtitle">Subscription & Bill Assistant</div>
        <h1 className="hero-title">Know where your money is going.</h1>
        <p className="hero-description">
          Paste your recurring subscriptions and recent utility bills. FinGuard's AI agent will calculate your monthly commitments and highlight unexpected bill changes in Indian Rupees (INR/₹).
        </p>
      </section>

      {/* Input Section */}
      <section className="input-card">
        <label className="input-label" htmlFor="expense-input">
          Subscriptions & Bills Text
        </label>
        <textarea
          id="expense-input"
          className="input-textarea"
          placeholder={`Paste your bills and subscriptions here...\n\nNetflix ₹649/month\nSpotify ₹119/month\nElectricity ₹1,850 → ₹2,430`}
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
        />

        {error && (
          <div style={{
            color: 'var(--accent-coral)',
            fontSize: '0.875rem',
            marginTop: '0.75rem',
            padding: '0.6rem 0.8rem',
            backgroundColor: 'var(--accent-coral-light)',
            borderRadius: 'var(--radius-sm)',
            fontWeight: '500'
          }}>
            {error}
          </div>
        )}

        <div className="input-actions">
          <button
            type="button"
            className="btn-sample"
            onClick={handleTrySample}
          >
            Try sample data
          </button>

          <button
            type="button"
            className="btn-primary"
            onClick={handleAnalyze}
            disabled={loading}
          >
            <PulseIcon size={18} color="#FFFFFF" />
            <span>Analyze my expenses</span>
          </button>
        </div>

        <SecurityNotice />
      </section>

      {/* Image-Based Bill Management Section */}
      <BillImageManager
        key={`bill-mgr-${user.user_id}`}
        onProgressEvent={recordProgressEvent}
        onAnalysisStart={() => {
          setProgressEvents([]);
          setCompletionMessage(null);
          setProcessingTitle('Analyzing your selected bills');
        }}
        onAnalysisResult={(analysis) => {
          setError(null);
          setAnalysisResult(analysis);
          setCompletionMessage('Your selected bill analysis is ready.');
        }}
        analyzingGlobal={loading}
        setAnalyzingGlobal={setLoading}
      />

      {/* User-Friendly Progress Indicator */}
      {loading && <ProcessingState events={progressEvents} title={processingTitle} />}

      {/* Analysis Results Display */}
      {analysisResult && !loading && (
        <section style={{ marginTop: '2.5rem' }}>
          <div className="results-header results-header-row">
            <h2 className="results-title">Your Financial Snapshot</h2>
            {completionMessage && (
              <span className="analysis-ready-badge" role="status">
                {completionMessage}
              </span>
            )}
          </div>

          <FinancialSnapshot snapshot={analysisResult.snapshot} />

          <SubscriptionList subscriptions={analysisResult.subscriptions} />

          <BillChangesList billChanges={analysisResult.bill_changes} />

          <Observations
            observations={analysisResult.observations}
            suggestions={analysisResult.suggestions}
          />
        </section>
      )}

      {/* Empty State message when no analysis performed yet */}
      {!analysisResult && !loading && (
        <div className="empty-state">
          <h3 className="empty-title">Your financial picture starts here.</h3>
          <p className="empty-desc">
            Paste your subscriptions and recent bills above, and FinGuard will organize the information for you.
          </p>
          <button className="btn-sample" onClick={handleTrySample}>
            Try sample data
          </button>
        </div>
      )}

      {/* Cancellation Helper Section */}
      <CancellationModal key={`sub-assist-${user.user_id}`} />
    </div>
  );
}

export default App;
