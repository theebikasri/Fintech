import React, { useEffect, useRef } from 'react';
import { ShieldIcon } from './Icons';

const STATUS_LABELS = {
  idle: 'Ready',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
};

export const AgentExecutionTrace = ({ events, status }) => {
  const listRef = useRef(null);

  useEffect(() => {
    if (status === 'running' && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [events, status]);

  return (
    <section className="execution-trace section-card" aria-live="polite" aria-label="Agent execution trace">
      <div className="section-title-row">
        <div className="section-title">
          <ShieldIcon size={18} color="#6B7C70" />
          <span>Agentic Tool Execution Trace</span>
        </div>
        <span className={`trace-status trace-status-${status}`}>
          <span className="trace-status-dot" />
          {STATUS_LABELS[status] || STATUS_LABELS.idle}
        </span>
      </div>

      <div className="trace-events" ref={listRef}>
        {events.length === 0 ? (
          <div className="trace-empty">Execution events will appear here when an analysis starts.</div>
        ) : events.map((event) => (
          <article className={`trace-event trace-event-${event.status}`} key={event.id}>
            <span className="trace-event-indicator" aria-hidden="true" />
            <div className="trace-event-content">
              <div className="trace-event-heading">
                <strong>{event.title}</strong>
                <span className={`trace-event-status trace-event-status-${event.status}`}>
                  {event.status === 'running' ? 'Running' : event.status === 'failed' ? 'Failed' : 'Completed'}
                </span>
              </div>
              {event.detail && <p>{event.detail}</p>}
              {event.timestamp && (
                <time dateTime={event.timestamp}>
                  {new Date(event.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                </time>
              )}
            </div>
          </article>
        ))}
      </div>
    </section>
  );
};