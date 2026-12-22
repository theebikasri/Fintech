import React, { useState } from 'react';
import { CopyIcon, CheckIcon } from './Icons';
import { converseWithSubscriptionAssistant } from '../services/api';
import { getLatestFriendlyMessage, sanitizeUserError } from '../utils/progressMessages';

export const CancellationModal = () => {
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState('Understanding your subscription question...');
  const [copiedEmail, setCopiedEmail] = useState(false);
  const [error, setError] = useState('');

  const handleSend = async () => {
    const userMessage = input.trim();
    if (!userMessage || loading) return;

    const nextMessages = [...messages, { role: 'user', content: userMessage }];
    setMessages(nextMessages);
    setInput('');
    setLoading(true);
    setStatusMessage('Understanding your subscription question...');
    setError('');
    const turnEvents = [];

    try {
      const history = messages.map(({ role, content }) => ({ role, content }));
      const data = await converseWithSubscriptionAssistant(userMessage, history, (event) => {
        const idx = turnEvents.findIndex((item) => item.id === event.id);
        if (idx < 0) turnEvents.push(event);
        else turnEvents[idx] = event;
        setStatusMessage(
          getLatestFriendlyMessage(turnEvents, 'subscription', 'Checking subscription details...')
        );
      });
      if (data.success && data.assistant_message) {
        setMessages([...nextMessages, {
          role: 'assistant',
          content: data.assistant_message,
          officialLinks: data.official_links || [],
          verifiedGuidance: data.verified_guidance || [],
          cancellationEmail: data.cancellation_email || null,
        }]);
      } else {
        setError(sanitizeUserError(data.error, 'The subscription assistant could not process that message. Please try again.'));
      }
    } catch (err) {
      console.error(err);
      setError(sanitizeUserError(err.message, 'The subscription assistant could not process that message. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const handleCopyEmail = async (email) => {
    try {
      await navigator.clipboard.writeText(`Subject: ${email.subject}\n\n${email.body}`);
      setCopiedEmail(true);
      setTimeout(() => setCopiedEmail(false), 2500);
    } catch {
      setError('Could not access the clipboard. Select and copy the draft text instead.');
    }
  };

  return (
    <div className="cancellation-card">
      <div className="section-title">Need help with a subscription?</div>
      <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
        Ask about cancellations, auto-renewal, refunds, charges, or billing. FinGuard will <strong>never</strong> access your account, cancel a service, or send an email for you.
      </p>

      <div className="cancel-chat" role="log" aria-live="polite" aria-label="Subscription assistant conversation">
        {messages.length === 0 && (
          <div className="cancel-chat-empty">For example: “I was charged for Netflix after canceling” or “Help me stop Spotify auto-renewal.”</div>
        )}
        {messages.map((message, index) => (
          <div className={`cancel-message cancel-message-${message.role}`} key={`${message.role}-${index}`}>
            <div className="cancel-message-content">{message.content}</div>
            {message.verifiedGuidance?.map((guidance, guidanceIndex) => (
              <div className="cancel-verified-guidance" key={`${guidance.service_name || 'general'}-${guidanceIndex}`}>
                <strong>Verified guidance{guidance.service_name ? ` for ${guidance.service_name}` : ''}</strong>
                {guidance.instructions?.length > 0 && (
                  <ol>
                    {guidance.instructions.map((instruction, instructionIndex) => <li key={instructionIndex}>{instruction}</li>)}
                  </ol>
                )}
                {guidance.guidance && <p>{guidance.guidance}</p>}
                {guidance.status_note && <p>{guidance.status_note}</p>}
                {guidance.verification_note && <p>{guidance.verification_note}</p>}
                {guidance.clarification_question && (
                  <p><strong>To route this correctly:</strong> {guidance.clarification_question}</p>
                )}
              </div>
            ))}
            {message.officialLinks?.length > 0 && (
              <div className="cancel-official-links">
                <strong>Official resources</strong>
                {message.officialLinks.map((link) => (
                  <a href={link.url} target="_blank" rel="noreferrer" key={link.url}>{link.label}</a>
                ))}
              </div>
            )}
            {message.cancellationEmail && (
              <div className="cancel-result-box">
                <div className="cancel-subject">Subject: {message.cancellationEmail.subject}</div>
                <div className="cancel-body">{message.cancellationEmail.body}</div>
                <div className="cancel-actions">
                  <button className="btn-secondary" onClick={() => handleCopyEmail(message.cancellationEmail)}>
                    {copiedEmail ? <CheckIcon size={16} color="#2E7D32" /> : <CopyIcon size={16} />}
                    <span>{copiedEmail ? 'Copied to clipboard' : 'Copy email draft'}</span>
                  </button>
                  <span className="cancel-email-note">Draft only; not sent.</span>
                </div>
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div className="cancel-progress-inline" role="status" aria-live="polite">
            <span className="progress-spinner progress-spinner-sm" aria-hidden="true" />
            <span>{statusMessage}</span>
          </div>
        )}
      </div>

      <div className="cancel-input-group">
        <textarea
          rows="2"
          className="cancel-input"
          placeholder="What would you like help with?"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              handleSend();
            }
          }}
          aria-label="Message the subscription assistant"
        />
        <button
          className="btn-primary"
          onClick={handleSend}
          disabled={loading || !input.trim()}
        >
          {loading ? 'Working...' : 'Send'}
        </button>
      </div>

      {error && <div className="cancellation-error" role="alert">{error}</div>}
    </div>
  );
};
