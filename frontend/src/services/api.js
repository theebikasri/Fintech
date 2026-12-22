/**
 * FinGuard AI API Service
 * Handles client-side API requests to the Flask Backend.
 */

const API_BASE = '/api';

export async function analyzeExpenses(text, onEvent) {
  try {
    const response = await fetch(`${API_BASE}/analyze/stream`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ text }),
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.error || 'We couldn\'t complete the analysis. Please check your connection and try again.');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let result = null;

    const handleBlock = (block) => {
      const dataLine = block.split(/\r?\n/).find((line) => line.startsWith('data:'));
      if (!dataLine) return;
      const message = JSON.parse(dataLine.slice(5).trim());
      if (message.kind === 'execution') {
        onEvent?.(message);
      } else if (message.kind === 'result') {
        result = message.result;
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() || '';
      blocks.forEach(handleBlock);
      if (done) break;
    }
    if (buffer.trim()) handleBlock(buffer);
    if (!result) throw new Error('The analysis stream ended without a result.');
    return result;
  } catch (error) {
    console.error('API analyzeExpenses error:', error);
    throw error;
  }
}

export async function generateCancellationMessage(subscription, onEvent) {
  try {
    return await analyzeExpenses(`Cancel ${subscription}`, onEvent);
  } catch (error) {
    console.error('API generateCancellationMessage error:', error);
    throw error;
  }
}

export async function converseWithSubscriptionAssistant(message, history, onEvent) {
  try {
    const response = await fetch(`${API_BASE}/subscription-assistant/stream`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, history }),
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.error || 'The subscription assistant could not process that message.');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let result = null;

    const handleBlock = (block) => {
      const dataLine = block.split(/\r?\n/).find((line) => line.startsWith('data:'));
      if (!dataLine) return;
      const event = JSON.parse(dataLine.slice(5).trim());
      if (event.kind === 'execution') onEvent?.(event);
      if (event.kind === 'result') result = event.result;
    };

    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() || '';
      blocks.forEach(handleBlock);
      if (done) break;
    }
    if (buffer.trim()) handleBlock(buffer);
    if (!result) throw new Error('The subscription assistant stream ended without a response.');
    return result;
  } catch (error) {
    console.error('API converseWithSubscriptionAssistant error:', error);
    throw error;
  }
}

export async function checkHealth() {
  try {
    const response = await fetch(`${API_BASE}/health`);
    return await response.json();
  } catch (error) {
    console.error('API checkHealth error:', error);
    return { status: 'error' };
  }
}

/* ============================================================================
 * Image-Based Bill Management API Helpers
 * ============================================================================ */

async function readSseStream(response, onEvent, missingResultMsg) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let result = null;

  const handleBlock = (block) => {
    const dataLine = block.split(/\r?\n/).find((line) => line.startsWith('data:'));
    if (!dataLine) return;
    const message = JSON.parse(dataLine.slice(5).trim());
    if (message.kind === 'execution') {
      onEvent?.(message);
    } else if (message.kind === 'result') {
      result = message.result;
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || '';
    blocks.forEach(handleBlock);
    if (done) break;
  }
  if (buffer.trim()) handleBlock(buffer);
  if (!result) throw new Error(missingResultMsg);
  return result;
}

export async function uploadBillImages(files) {
  const formData = new FormData();
  Array.from(files).forEach((file) => {
    formData.append('files', file);
  });

  const response = await fetch(`${API_BASE}/bill-images/upload`, {
    method: 'POST',
    credentials: 'include',
    body: formData,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || 'Could not upload bill image(s).');
  }
  return data;
}

export async function removeUploadedBillImage(uploadId) {
  const response = await fetch(`${API_BASE}/bill-images/uploads/${encodeURIComponent(uploadId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  return response.json().catch(() => ({ success: response.ok }));
}

export async function extractBillImage(uploadId, onEvent) {
  const response = await fetch(`${API_BASE}/bill-images/extract/stream`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ upload_id: uploadId }),
  });

  if (!response.ok) {
    const errData = await response.json().catch(() => ({}));
    throw new Error(errData.error || 'Could not extract bill details from image.');
  }

  return readSseStream(response, onEvent, 'The bill extraction stream ended without a result.');
}

export async function storeVerifiedBill(uploadId, billData, allowDuplicate = false) {
  const response = await fetch(`${API_BASE}/bill-images/store`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      upload_id: uploadId,
      bill_data: billData,
      allow_duplicate: allowDuplicate,
    }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok && !data.duplicate) {
    throw new Error(data.error || 'Could not store verified bill.');
  }
  return { ...data, status: response.status };
}

export async function listStoredBills() {
  const response = await fetch(`${API_BASE}/bill-images`, {
    credentials: 'include',
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || 'Could not load stored bills.');
  }
  return data.bills || [];
}

export async function deleteStoredBill(billId) {
  const response = await fetch(`${API_BASE}/bill-images/${encodeURIComponent(billId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || 'Could not delete stored bill.');
  }
  return data;
}

export async function analyzeSelectedBills({ selectedStoredIds, selectedUploadedBills }, onEvent) {
  const response = await fetch(`${API_BASE}/bill-images/analyze/stream`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      selected_stored_ids: selectedStoredIds || [],
      selected_uploaded_bills: selectedUploadedBills || [],
    }),
  });

  if (!response.ok) {
    const errData = await response.json().catch(() => ({}));
    throw new Error(errData.error || 'Could not analyze the selected bills.');
  }

  return readSseStream(response, onEvent, 'The selective bill analysis stream ended without a result.');
}

/* ============================================================================
 * Authentication & User History API Helpers
 * ============================================================================ */

export async function getCurrentUser() {
  const response = await fetch(`${API_BASE}/auth/me`, {
    credentials: 'include',
  });
  const data = await response.json().catch(() => ({ authenticated: false, user: null }));
  return data.authenticated ? data.user : null;
}

export async function loginUser(email, password) {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || 'Invalid email or password.');
  }
  return data;
}

export async function registerUser({ name, email, password, confirmPassword }) {
  const response = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name,
      email,
      password,
      confirm_password: confirmPassword,
    }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || 'Could not create your account.');
  }
  return data;
}

export async function logoutUser() {
  await fetch(`${API_BASE}/auth/logout`, {
    method: 'POST',
    credentials: 'include',
  });
}

export async function getUserHistory() {
  const response = await fetch(`${API_BASE}/user/history`, {
    credentials: 'include',
  });
  if (!response.ok) return { history: [], latest_analysis: null };
  return response.json().catch(() => ({ history: [], latest_analysis: null }));
}
