/**
 * Maps internal backend execution events into simple, user-friendly progress messages.
 * Preserves real-time accuracy by only reflecting events that have actually occurred.
 */

const ANALYSIS_EVENT_MAP = [
  { match: 'bill image uploaded', label: 'Reading your bill...' },
  { match: 'image validation completed', label: 'Checking your bill image...' },
  { match: 'gemini bill information extraction', label: 'Extracting bill information...' },
  { match: 'bill information extracted', label: 'Reviewing extracted bill details...' },
  { match: 'stored bill retrieved', label: 'Loading your saved bills...' },
  { match: 'selected bills prepared', label: 'Preparing your selected bills...' },
  { match: 'user request received', label: 'Reading your expenses...' },
  { match: 'supervisor analyzing', label: 'Understanding your expenses and bills...' },
  { match: 'gemini intent extraction', label: 'Extracting your bills and subscriptions...' },
  { match: 'deterministic intent extraction', label: 'Organizing your bills and subscriptions...' },
  { match: 'task delegated to bill agent', label: 'Checking your bills...' },
  { match: 'retrieve historical bill records', label: 'Checking your previous bills...' },
  { match: 'get_previous_bill', label: 'Checking your previous bills...' },
  { match: 'use supplied bill comparison', label: 'Comparing monthly expenses...' },
  { match: 'calculate_bill_change', label: 'Calculating your bill difference...' },
  { match: 'save_bill', label: 'Updating your bill history...' },
  { match: 'store bill record', label: 'Updating your bill history...' },
  { match: 'task delegated to subscription agent', label: 'Reviewing your recurring subscriptions...' },
  { match: 'cancellation', label: 'Preparing your cancellation draft...' },
  { match: 'final response generated', label: 'Preparing your financial insights...' },
];

const SUBSCRIPTION_EVENT_MAP = [
  { match: 'gemini subscription assistant', label: 'Understanding your subscription question...' },
  { match: 'gemini intent classification', label: 'Understanding your subscription question...' },
  { match: 'identify_subscription', label: 'Identifying the subscription service...' },
  { match: 'get_cancellation_guide', label: 'Checking official cancellation steps...' },
  { match: 'get_auto_renewal_guide', label: 'Checking auto-renewal details...' },
  { match: 'get_refund_guidance', label: 'Reviewing refund guidance...' },
  { match: 'get_charge_dispute_guidance', label: 'Checking guidance for unexpected charges...' },
  { match: 'get_subscription_status_guidance', label: 'Checking how to verify subscription status...' },
  { match: 'generate_cancellation_email', label: 'Drafting your cancellation email...' },
  { match: 'gemini selected tool', label: 'Looking up verified subscription guidance...' },
  { match: 'final response generated', label: 'Preparing your answer...' },
];

export function mapEventToFriendlyMessage(event, mode = 'analysis') {
  if (!event || !event.title) return null;
  const titleLower = String(event.title).toLowerCase();
  const table = mode === 'subscription' ? SUBSCRIPTION_EVENT_MAP : ANALYSIS_EVENT_MAP;
  for (const entry of table) {
    if (titleLower.includes(entry.match)) {
      return entry.label;
    }
  }
  return null;
}

/**
 * Builds a deduplicated, ordered list of user-friendly progress steps
 * strictly from real backend events received so far.
 */
export function buildFriendlyProgressSteps(events = [], mode = 'analysis') {
  const steps = [];
  const indexByLabel = new Map();

  for (const event of events) {
    const label = mapEventToFriendlyMessage(event, mode);
    if (!label) continue;

    const status = event.status === 'failed' ? 'failed' : event.status === 'running' ? 'running' : 'completed';
    if (indexByLabel.has(label)) {
      steps[indexByLabel.get(label)] = { label, status };
    } else {
      indexByLabel.set(label, steps.length);
      steps.push({ label, status });
    }
  }

  return steps;
}

export function getLatestFriendlyMessage(events = [], mode = 'analysis', fallback = 'Preparing your financial insights...') {
  const steps = buildFriendlyProgressSteps(events, mode);
  if (steps.length === 0) return fallback;
  const runningStep = [...steps].reverse().find((s) => s.status === 'running');
  if (runningStep) return runningStep.label;
  return steps[steps.length - 1].label;
}

export function sanitizeUserError(message, fallback) {
  if (!message || typeof message !== 'string') return fallback;
  return message
    .replace(/\bGemini\s+API\b/gi, 'FinGuard')
    .replace(/\bGemini\b/gi, 'FinGuard')
    .replace(/\bGEMINI_API_KEY\b/g, 'the AI service key')
    .replace(/\bFAISS\b/gi, 'bill history');
}
