import React, { useEffect, useRef, useState } from 'react';
import {
  uploadBillImages,
  removeUploadedBillImage,
  extractBillImage,
  storeVerifiedBill,
  listStoredBills,
  deleteStoredBill,
  analyzeSelectedBills,
} from '../services/api';
import { PulseIcon, ShieldIcon } from './Icons';
import { getLatestFriendlyMessage, sanitizeUserError } from '../utils/progressMessages';

const BILL_CATEGORIES = [
  'Electricity',
  'Water',
  'Gas',
  'Broadband',
  'Mobile',
  'DTH',
  'Insurance',
  'Subscription',
  'Other',
];

const ACCEPTED_TYPES = '.jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf';
const MAX_CLIENT_BYTES = 10 * 1024 * 1024;

function formatInrClient(value) {
  if (value === null || value === undefined || value === '') return 'Not extracted';
  const num = Number(String(value).replace(/[₹,]/g, '').trim());
  if (Number.isNaN(num)) return 'Not extracted';
  return `₹${Math.round(num).toLocaleString('en-IN')}`;
}

function formatFileSize(bytes) {
  if (!bytes) return '0 KB';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

const EMPTY_FORM = {
  category: '',
  provider: '',
  amount: '',
  billing_month: '',
  billing_period: '',
  bill_date: '',
  due_date: '',
  payment_date: '',
  other_details: '',
};

export const BillImageManager = ({
  onProgressEvent,
  onAnalysisStart,
  onAnalysisResult,
  analyzingGlobal,
  setAnalyzingGlobal,
}) => {
  const fileInputRef = useRef(null);

  // Temporary uploaded bills (NOT stored permanently until user clicks Store Bill)
  const [uploadedBills, setUploadedBills] = useState([]);
  // Permanently stored bills from backend Bill Library
  const [storedBills, setStoredBills] = useState([]);
  const [loadingLibrary, setLoadingLibrary] = useState(true);

  // Explicit selection state (only selected bills are analyzed)
  const [selectedStoredIds, setSelectedStoredIds] = useState([]);
  const [selectedUploadIds, setSelectedUploadIds] = useState([]);

  // UI states
  const [uploading, setUploading] = useState(false);
  const [bannerError, setBannerError] = useState(null);
  const [bannerSuccess, setBannerSuccess] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [previewModal, setPreviewModal] = useState(null);
  const [showLibrary, setShowLibrary] = useState(true);

  const loadStoredLibrary = async () => {
    setLoadingLibrary(true);
    try {
      const bills = await listStoredBills();
      setStoredBills(bills);
    } catch (err) {
      setBannerError(err.message || 'Could not load stored bills.');
    } finally {
      setLoadingLibrary(false);
    }
  };

  useEffect(() => {
    loadStoredLibrary();
  }, []);

  const handleFileInputChange = async (event) => {
    const files = Array.from(event.target.files || []);
    event.target.value = '';
    if (files.length === 0) return;

    setBannerError(null);
    setBannerSuccess(null);

    const validFiles = [];
    const clientErrors = [];
    for (const file of files) {
      const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
      if (!['.jpg', '.jpeg', '.png', '.webp', '.pdf'].includes(ext)) {
        clientErrors.push(`${file.name}: Unsupported file type (use JPG, PNG, WEBP, or PDF).`);
        continue;
      }
      if (file.size === 0) {
        clientErrors.push(`${file.name}: File is empty.`);
        continue;
      }
      if (file.size > MAX_CLIENT_BYTES) {
        clientErrors.push(`${file.name}: Exceeds 10 MB size limit.`);
        continue;
      }
      validFiles.push(file);
    }

    if (clientErrors.length > 0 && validFiles.length === 0) {
      setBannerError(clientErrors.join(' '));
      return;
    }

    setUploading(true);

    try {
      const res = await uploadBillImages(validFiles);
      const newItems = (res.uploads || []).map((u) => ({
        upload_id: u.upload_id,
        original_filename: u.original_filename,
        mime_type: u.mime_type,
        size_bytes: u.size_bytes,
        preview_url: u.preview_url,
        duplicate_of: u.duplicate_of || null,
        status: 'uploaded', // uploaded | extracting | extracted | verified | error
        progressMessage: '',
        error: null,
        readability: null,
        missing_fields: [],
        extraction_notes: '',
        form: { ...EMPTY_FORM },
        showForm: false,
        storing: false,
        duplicateConflict: null,
      }));

      setUploadedBills((prev) => [...newItems, ...prev]);

      const allErrors = [...clientErrors, ...(res.errors || []).map((e) => `${e.filename}: ${e.error}`)];
      if (allErrors.length > 0) {
        setBannerError(allErrors.join(' '));
      } else if (newItems.length > 0) {
        setBannerSuccess(`${newItems.length} bill file(s) uploaded and ready for extraction.`);
      }
    } catch (err) {
      setBannerError(err.message || 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const updateUploadedItem = (uploadId, updater) => {
    setUploadedBills((prev) =>
      prev.map((item) => (item.upload_id === uploadId ? updater(item) : item))
    );
  };

  const handleRemoveUploaded = async (uploadId) => {
    setBannerError(null);
    setSelectedUploadIds((prev) => prev.filter((id) => id !== uploadId));
    setUploadedBills((prev) => prev.filter((item) => item.upload_id !== uploadId));
    try {
      await removeUploadedBillImage(uploadId);
    } catch {
      // Best-effort cleanup of temp file
    }
  };

  const handleExtractOne = async (uploadId) => {
    setBannerError(null);
    setBannerSuccess(null);
    updateUploadedItem(uploadId, (item) => ({
      ...item,
      status: 'extracting',
      progressMessage: 'Reading your bill...',
      error: null,
    }));

    const itemEvents = [];
    try {
      const res = await extractBillImage(uploadId, (event) => {
        const idx = itemEvents.findIndex((e) => e.id === event.id);
        if (idx < 0) itemEvents.push(event);
        else itemEvents[idx] = event;
        const friendly = getLatestFriendlyMessage(itemEvents, 'analysis', 'Extracting bill information...');
        updateUploadedItem(uploadId, (item) => ({
          ...item,
          progressMessage: friendly,
        }));
      });
      if (res.success && res.extracted) {
        const ex = res.extracted;
        updateUploadedItem(uploadId, (item) => ({
          ...item,
          status: 'extracted',
          progressMessage: '',
          error: null,
          readability: res.readability || 'partial',
          missing_fields: res.missing_fields || [],
          extraction_notes: res.extraction_notes || '',
          showForm: true,
          form: {
            category: ex.category || '',
            provider: ex.provider || '',
            amount: ex.amount !== null && ex.amount !== undefined ? String(ex.amount) : '',
            billing_month: ex.billing_month || '',
            billing_period: ex.billing_period || '',
            bill_date: ex.bill_date || '',
            due_date: ex.due_date || '',
            payment_date: ex.payment_date || '',
            other_details: ex.other_details || '',
          },
        }));
      } else {
        updateUploadedItem(uploadId, (item) => ({
          ...item,
          status: 'error',
          progressMessage: '',
          error: sanitizeUserError(res.error, 'Could not read this bill automatically. You can retry or enter details manually.'),
          showForm: true,
        }));
      }
    } catch (err) {
      updateUploadedItem(uploadId, (item) => ({
        ...item,
        status: 'error',
        progressMessage: '',
        error: sanitizeUserError(err.message, 'Could not read this bill automatically. You can retry or enter details manually.'),
        showForm: true,
      }));
    }
  };

  const handleExtractAll = async () => {
    const pending = uploadedBills.filter((b) => b.status === 'uploaded' || b.status === 'error');
    for (const item of pending) {
      await handleExtractOne(item.upload_id);
    }
  };

  const handleFormFieldChange = (uploadId, field, value) => {
    updateUploadedItem(uploadId, (item) => ({
      ...item,
      status: item.status === 'verified' ? 'extracted' : item.status,
      error: null,
      duplicateConflict: null,
      form: {
        ...item.form,
        [field]: value,
      },
    }));
  };

  const handleVerifyBill = (uploadId) => {
    const item = uploadedBills.find((b) => b.upload_id === uploadId);
    if (!item) return;

    const category = item.form.category.trim();
    const numericAmount = Number(String(item.form.amount).replace(/[₹,]/g, '').trim());
    if (!category) {
      updateUploadedItem(uploadId, (it) => ({ ...it, error: 'Please select a bill category before confirming.' }));
      return;
    }
    if (!item.form.amount.trim() || Number.isNaN(numericAmount) || numericAmount < 0) {
      updateUploadedItem(uploadId, (it) => ({ ...it, error: 'Please enter a valid INR bill amount before confirming.' }));
      return;
    }

    updateUploadedItem(uploadId, (it) => ({
      ...it,
      status: 'verified',
      error: null,
    }));

    // Auto-select verified bill for analysis (user can still deselect anytime)
    setSelectedUploadIds((prev) => (prev.includes(uploadId) ? prev : [...prev, uploadId]));
  };

  const handleStoreBill = async (uploadId, allowDuplicate = false) => {
    const item = uploadedBills.find((b) => b.upload_id === uploadId);
    if (!item) return;

    const category = item.form.category.trim();
    const numericAmount = Number(String(item.form.amount).replace(/[₹,]/g, '').trim());
    if (!category || !item.form.amount.trim() || Number.isNaN(numericAmount) || numericAmount < 0) {
      updateUploadedItem(uploadId, (it) => ({
        ...it,
        error: 'Verify both bill category and a valid INR amount before storing permanently.',
      }));
      return;
    }

    setBannerError(null);
    setBannerSuccess(null);
    updateUploadedItem(uploadId, (it) => ({ ...it, storing: true, error: null }));

    try {
      const res = await storeVerifiedBill(
        uploadId,
        {
          ...item.form,
          category,
          amount: numericAmount,
          verified: true,
        },
        allowDuplicate
      );

      if (res.duplicate) {
        updateUploadedItem(uploadId, (it) => ({
          ...it,
          storing: false,
          duplicateConflict: res.existing_bill || { category, amount_formatted: formatInrClient(numericAmount) },
          error: res.error,
        }));
        return;
      }

      if (res.success && res.bill) {
        const wasSelected = selectedUploadIds.includes(uploadId);
        // Remove from temporary uploaded queue and add to permanent stored library
        setUploadedBills((prev) => prev.filter((b) => b.upload_id !== uploadId));
        setSelectedUploadIds((prev) => prev.filter((id) => id !== uploadId));
        setStoredBills((prev) => [res.bill, ...prev]);
        if (wasSelected) {
          setSelectedStoredIds((prev) => (prev.includes(res.bill.bill_id) ? prev : [...prev, res.bill.bill_id]));
        }
        setShowLibrary(true);
        setBannerSuccess(
          `Stored "${res.bill.category}" (${res.bill.amount_formatted}) permanently in your Bill Library.`
        );
      }
    } catch (err) {
      updateUploadedItem(uploadId, (it) => ({
        ...it,
        storing: false,
        error: err.message || 'Could not store this bill.',
      }));
    }
  };

  const handleToggleStoredSelect = (billId) => {
    setSelectedStoredIds((prev) =>
      prev.includes(billId) ? prev.filter((id) => id !== billId) : [...prev, billId]
    );
  };

  const handleToggleUploadSelect = (uploadId) => {
    setSelectedUploadIds((prev) =>
      prev.includes(uploadId) ? prev.filter((id) => id !== uploadId) : [...prev, uploadId]
    );
  };

  const handleDeleteStored = async (billId) => {
    setDeletingId(billId);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      await deleteStoredBill(billId);
      setStoredBills((prev) => prev.filter((b) => b.bill_id !== billId));
      setSelectedStoredIds((prev) => prev.filter((id) => id !== billId));
      setConfirmDeleteId(null);
      setBannerSuccess('Stored bill and image file were permanently deleted.');
    } catch (err) {
      setBannerError(err.message || 'Could not delete stored bill.');
    } finally {
      setDeletingId(null);
    }
  };

  const selectedStoredObjects = storedBills.filter((b) => selectedStoredIds.includes(b.bill_id));
  const selectedUploadedObjects = uploadedBills.filter(
    (b) => selectedUploadIds.includes(b.upload_id) && b.status === 'verified'
  );
  const totalSelectedCount = selectedStoredObjects.length + selectedUploadedObjects.length;

  const handleClearSelection = () => {
    setSelectedStoredIds([]);
    setSelectedUploadIds([]);
  };

  const handleAnalyzeSelected = async () => {
    if (totalSelectedCount === 0) {
      setBannerError('Select at least one verified uploaded bill or stored bill to analyze.');
      return;
    }

    setBannerError(null);
    setBannerSuccess(null);
    setAnalyzingGlobal?.(true);
    onAnalysisStart?.();

    try {
      const payload = {
        selectedStoredIds: selectedStoredObjects.map((b) => b.bill_id),
        selectedUploadedBills: selectedUploadedObjects.map((b) => ({
          upload_id: b.upload_id,
          original_filename: b.original_filename,
          category: b.form.category.trim(),
          provider: b.form.provider.trim() || null,
          amount: Number(String(b.form.amount).replace(/[₹,]/g, '').trim()),
          billing_month: b.form.billing_month.trim() || null,
          billing_period: b.form.billing_period.trim() || null,
          bill_date: b.form.bill_date.trim() || null,
          due_date: b.form.due_date.trim() || null,
          payment_date: b.form.payment_date.trim() || null,
          other_details: b.form.other_details.trim() || null,
        })),
      };

      const data = await analyzeSelectedBills(payload, onProgressEvent);
      if (data.success && data.analysis) {
        onAnalysisResult?.(data.analysis);
      } else {
        setBannerError(data.error || 'Could not analyze the selected bills.');
      }
    } catch (err) {
      setBannerError(err.message || 'Could not analyze the selected bills.');
    } finally {
      setAnalyzingGlobal?.(false);
    }
  };

  const pendingExtractCount = uploadedBills.filter(
    (b) => b.status === 'uploaded' || b.status === 'error'
  ).length;

  return (
    <section className="section-card bill-img-section" aria-label="Image-based bill management">
      <div className="section-title-row bill-img-header-row">
        <div>
          <div className="section-title">
            <ShieldIcon size={18} color="#1A1D2E" />
            <span>Image-Based Bill Management</span>
          </div>
          <p className="bill-img-subtitle">
            Upload bill images or PDFs, extract and verify details automatically, save them to your Bill Library, and analyze only the bills you select.
          </p>
        </div>

        <div className="bill-img-header-actions">
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_TYPES}
            multiple
            className="bill-img-file-input"
            onChange={handleFileInputChange}
          />
          <button
            type="button"
            className="btn-primary"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading || analyzingGlobal}
          >
            {uploading ? 'Uploading...' : 'Upload Bill Images'}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setShowLibrary((v) => !v)}
          >
            {showLibrary ? `Hide Stored Bills (${storedBills.length})` : `Stored Bills (${storedBills.length})`}
          </button>
        </div>
      </div>

      {/* Privacy Warning Banner */}
      <div className="security-banner bill-img-privacy-banner">
        <ShieldIcon size={18} color="#6B7C70" />
        <span>
          <strong>Document Privacy Warning:</strong> Upload utility or subscription bills only (JPG, PNG, WEBP, PDF up to 10 MB). Do not upload images containing passwords, PINs, OTPs, CVVs, or banking credentials.
        </span>
      </div>

      {bannerError && (
        <div className="bill-img-alert bill-img-alert-error" role="alert">
          <span>{bannerError}</span>
          <button type="button" className="bill-img-dismiss" onClick={() => setBannerError(null)}>
            Dismiss
          </button>
        </div>
      )}

      {bannerSuccess && (
        <div className="bill-img-alert bill-img-alert-success" role="status">
          <span>{bannerSuccess}</span>
          <button type="button" className="bill-img-dismiss" onClick={() => setBannerSuccess(null)}>
            Dismiss
          </button>
        </div>
      )}

      {/* A. Newly Uploaded (Temporary, Not Yet Permanently Stored) Bills */}
      {uploadedBills.length > 0 && (
        <div className="bill-img-subsection">
          <div className="bill-img-subhead">
            <div>
              <h3 className="bill-img-subheading">
                Uploaded Bills — Temporary Staging ({uploadedBills.length})
              </h3>
              <p className="bill-img-subnote">
                Uploaded images are NOT permanently saved until you verify the extracted details and click Store Bill.
              </p>
            </div>
            {pendingExtractCount > 1 && (
              <button
                type="button"
                className="btn-secondary"
                onClick={handleExtractAll}
                disabled={analyzingGlobal}
              >
                Extract All ({pendingExtractCount})
              </button>
            )}
          </div>

          <div className="bill-img-upload-list">
            {uploadedBills.map((item) => {
              const isPdf = item.mime_type === 'application/pdf';
              const isSelected = selectedUploadIds.includes(item.upload_id);
              const missingSet = new Set(item.missing_fields || []);

              return (
                <article key={item.upload_id} className={`bill-img-card ${isSelected ? 'bill-img-card-selected' : ''}`}>
                  <div className="bill-img-card-top">
                    <button
                      type="button"
                      className="bill-img-thumb-btn"
                      onClick={() =>
                        setPreviewModal({
                          url: item.preview_url,
                          filename: item.original_filename,
                          isPdf,
                        })
                      }
                      title="Click to preview full bill"
                    >
                      {isPdf ? (
                        <span className="bill-img-pdf-thumb">PDF</span>
                      ) : (
                        <img src={item.preview_url} alt={item.original_filename} className="bill-img-thumb" />
                      )}
                    </button>

                    <div className="bill-img-card-meta">
                      <div className="bill-img-filename-row">
                        <strong className="bill-img-filename">{item.original_filename}</strong>
                        <span className={`bill-img-status-badge status-${item.status}`}>
                          {item.status === 'uploaded' && 'Uploaded (Not Stored)'}
                          {item.status === 'extracting' && (item.progressMessage || 'Extracting bill information...')}
                          {item.status === 'extracted' && 'Extracted — Verify'}
                          {item.status === 'verified' && 'Verified'}
                          {item.status === 'error' && 'Extraction Issue'}
                        </span>
                      </div>
                      <div className="bill-img-fileinfo">
                        {formatFileSize(item.size_bytes)} · {item.mime_type}
                        {item.form.amount && ` · ${formatInrClient(item.form.amount)}`}
                      </div>

                      {item.duplicate_of && (
                        <div className="bill-img-warning-note">
                          Matches an already stored bill: {item.duplicate_of.category} ({item.duplicate_of.amount_formatted}).
                        </div>
                      )}

                      <div className="bill-img-card-actions">
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => handleExtractOne(item.upload_id)}
                          disabled={item.status === 'extracting'}
                        >
                          {item.status === 'extracting'
                            ? 'Extracting...'
                            : item.showForm
                            ? 'Re-extract Details'
                            : 'Extract Bill Details'}
                        </button>

                        {!item.showForm && (
                          <button
                            type="button"
                            className="btn-sample"
                            onClick={() =>
                              updateUploadedItem(item.upload_id, (it) => ({ ...it, showForm: true }))
                            }
                          >
                            Enter Manually
                          </button>
                        )}

                        {item.status === 'verified' && (
                          <label className="bill-img-select-toggle">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => handleToggleUploadSelect(item.upload_id)}
                            />
                            <span>Select for Analysis</span>
                          </label>
                        )}

                        <button
                          type="button"
                          className="bill-img-danger-link"
                          onClick={() => handleRemoveUploaded(item.upload_id)}
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  </div>

                  {item.error && (
                    <div className="bill-img-inline-error">
                      <span>{item.error}</span>
                      {item.duplicateConflict && (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => handleStoreBill(item.upload_id, true)}
                          disabled={item.storing}
                        >
                          Store Copy Anyway
                        </button>
                      )}
                    </div>
                  )}

                  {item.showForm && (
                    <div className="bill-img-verify-panel">
                      <div className="bill-img-verify-head">
                        <strong>Extracted Bill Details — Review & Correct Before Saving</strong>
                        {item.readability && (
                          <span className={`bill-img-readability readability-${item.readability}`}>
                            Readability: {item.readability}
                          </span>
                        )}
                      </div>

                      {item.extraction_notes && (
                        <p className="bill-img-notes">{item.extraction_notes}</p>
                      )}

                      <div className="bill-img-form-grid">
                        <label className="bill-img-field">
                          <span>
                            Bill Category *
                            {missingSet.has('category') && !item.form.category && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <select
                            value={item.form.category}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'category', e.target.value)}
                          >
                            <option value="">Select category...</option>
                            {BILL_CATEGORIES.map((cat) => (
                              <option key={cat} value={cat}>
                                {cat}
                              </option>
                            ))}
                          </select>
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Service Provider
                            {missingSet.has('provider') && !item.form.provider && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="e.g., BESCOM, Airtel, Tata Power"
                            value={item.form.provider}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'provider', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Total Amount (₹ INR) *
                            {missingSet.has('amount') && !item.form.amount && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="number"
                            step="0.01"
                            min="0"
                            placeholder="e.g., 2430"
                            value={item.form.amount}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'amount', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Billing Month
                            {missingSet.has('billing_month') && !item.form.billing_month && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="e.g., October 2026"
                            value={item.form.billing_month}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'billing_month', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Billing Period
                            {missingSet.has('billing_period') && !item.form.billing_period && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="e.g., 01 Sep 2026 - 30 Sep 2026"
                            value={item.form.billing_period}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'billing_period', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Bill Generation Date
                            {missingSet.has('bill_date') && !item.form.bill_date && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="YYYY-MM-DD (from bill)"
                            value={item.form.bill_date}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'bill_date', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Due Date
                            {missingSet.has('due_date') && !item.form.due_date && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="YYYY-MM-DD (if shown)"
                            value={item.form.due_date}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'due_date', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field">
                          <span>
                            Payment Date
                            {missingSet.has('payment_date') && !item.form.payment_date && (
                              <em className="bill-img-missing-tag">Not extracted</em>
                            )}
                          </span>
                          <input
                            type="text"
                            placeholder="Only if paid receipt"
                            value={item.form.payment_date}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'payment_date', e.target.value)}
                          />
                        </label>

                        <label className="bill-img-field bill-img-field-wide">
                          <span>Other Relevant Details</span>
                          <input
                            type="text"
                            placeholder="Units consumed, plan name, consumer reference (no sensitive info)"
                            value={item.form.other_details}
                            onChange={(e) => handleFormFieldChange(item.upload_id, 'other_details', e.target.value)}
                          />
                        </label>
                      </div>

                      <div className="bill-img-verify-actions">
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => handleVerifyBill(item.upload_id)}
                        >
                          {item.status === 'verified' ? 'Verified ✓' : 'Confirm & Verify'}
                        </button>

                        <button
                          type="button"
                          className="btn-primary"
                          onClick={() => handleStoreBill(item.upload_id, false)}
                          disabled={item.storing}
                        >
                          {item.storing ? 'Storing...' : 'Store Bill Permanently'}
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </div>
      )}

      {/* B. Persistent Stored Bill Library */}
      {showLibrary && (
        <div className="bill-img-subsection">
          <div className="bill-img-subhead">
            <div>
              <h3 className="bill-img-subheading">
                Stored Bill Library ({storedBills.length})
              </h3>
              <p className="bill-img-subnote">
                Permanently saved bills persist across restarts. Select only the specific bills you want to include in your next analysis.
              </p>
            </div>
            <button
              type="button"
              className="btn-sample"
              onClick={loadStoredLibrary}
              disabled={loadingLibrary}
            >
              {loadingLibrary ? 'Refreshing...' : 'Refresh Library'}
            </button>
          </div>

          {loadingLibrary ? (
            <div className="bill-img-empty">Loading stored bills...</div>
          ) : storedBills.length === 0 ? (
            <div className="bill-img-empty">
              No bills stored yet. Upload a bill image above, extract and verify its details, and click <strong>Store Bill Permanently</strong>.
            </div>
          ) : (
            <div className="bill-img-library-grid">
              {storedBills.map((bill) => {
                const isSelected = selectedStoredIds.includes(bill.bill_id);
                const isPdf = bill.mime_type === 'application/pdf';
                const isConfirmingDelete = confirmDeleteId === bill.bill_id;

                return (
                  <article
                    key={bill.bill_id}
                    className={`bill-img-lib-card ${isSelected ? 'bill-img-card-selected' : ''}`}
                  >
                    <div className="bill-img-lib-top">
                      <label className="bill-img-lib-check" title="Select bill for analysis">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => handleToggleStoredSelect(bill.bill_id)}
                        />
                      </label>

                      <button
                        type="button"
                        className="bill-img-thumb-btn bill-img-thumb-sm"
                        onClick={() =>
                          setPreviewModal({
                            url: bill.file_url,
                            filename: bill.original_filename,
                            isPdf,
                          })
                        }
                        title="Preview stored bill"
                      >
                        {isPdf ? (
                          <span className="bill-img-pdf-thumb">PDF</span>
                        ) : (
                          <img src={bill.file_url} alt={bill.original_filename} className="bill-img-thumb" />
                        )}
                      </button>

                      <div className="bill-img-lib-info">
                        <div className="bill-img-lib-title-row">
                          <strong>{bill.category}</strong>
                          <span className="bill-img-lib-amount">{bill.amount_formatted}</span>
                        </div>
                        {bill.provider && <div className="bill-img-lib-provider">{bill.provider}</div>}
                        <div className="bill-img-lib-dates">
                          {bill.billing_month && <span>Month: {bill.billing_month}</span>}
                          {bill.bill_date && <span>Bill Date: {bill.bill_date}</span>}
                          {bill.due_date && <span>Due: {bill.due_date}</span>}
                          {bill.payment_date && <span>Paid: {bill.payment_date}</span>}
                        </div>
                        <div className="bill-img-lib-file">{bill.original_filename}</div>
                      </div>
                    </div>

                    <div className="bill-img-lib-footer">
                      <span className="bill-img-verified-pill">
                        {bill.verification_status === 'verified' ? 'Verified' : 'Saved'}
                      </span>

                      {isConfirmingDelete ? (
                        <div className="bill-img-confirm-row">
                          <span className="bill-img-confirm-label">Delete permanently?</span>
                          <button
                            type="button"
                            className="bill-img-confirm-yes"
                            onClick={() => handleDeleteStored(bill.bill_id)}
                            disabled={deletingId === bill.bill_id}
                          >
                            {deletingId === bill.bill_id ? 'Deleting...' : 'Confirm'}
                          </button>
                          <button
                            type="button"
                            className="bill-img-confirm-no"
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="bill-img-danger-link"
                          onClick={() => setConfirmDeleteId(bill.bill_id)}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* C. Selective Analysis Bar */}
      <div className="bill-img-selection-bar">
        <div className="bill-img-selection-summary">
          <div className="bill-img-selection-title">
            Selected for Analysis ({totalSelectedCount})
          </div>
          {totalSelectedCount === 0 ? (
            <p className="bill-img-subnote">
              Select one or more stored bills and/or newly verified uploads. Only explicitly selected bills are analyzed.
            </p>
          ) : (
            <div className="bill-img-chips">
              {selectedUploadedObjects.map((b) => (
                <span key={b.upload_id} className="bill-img-chip bill-img-chip-new">
                  New: {b.form.category} · {formatInrClient(b.form.amount)}
                  {b.form.billing_month ? ` (${b.form.billing_month})` : ''}
                  <button
                    type="button"
                    aria-label={`Remove ${b.form.category} from selection`}
                    onClick={() => handleToggleUploadSelect(b.upload_id)}
                  >
                    ×
                  </button>
                </span>
              ))}
              {selectedStoredObjects.map((b) => (
                <span key={b.bill_id} className="bill-img-chip">
                  Stored: {b.category} · {b.amount_formatted}
                  {b.billing_month ? ` (${b.billing_month})` : ''}
                  <button
                    type="button"
                    aria-label={`Remove ${b.category} from selection`}
                    onClick={() => handleToggleStoredSelect(b.bill_id)}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="bill-img-selection-actions">
          {totalSelectedCount > 0 && (
            <button
              type="button"
              className="btn-sample"
              onClick={handleClearSelection}
              disabled={analyzingGlobal}
            >
              Clear Selection
            </button>
          )}
          <button
            type="button"
            className="btn-primary"
            onClick={handleAnalyzeSelected}
            disabled={totalSelectedCount === 0 || analyzingGlobal}
          >
            <PulseIcon size={18} color="#FFFFFF" />
            <span>{analyzingGlobal ? 'Analyzing...' : `Analyze Selected Bills (${totalSelectedCount})`}</span>
          </button>
        </div>
      </div>

      {/* Image/PDF Full Preview Modal */}
      {previewModal && (
        <div
          className="bill-img-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={`Preview of ${previewModal.filename}`}
          onClick={() => setPreviewModal(null)}
        >
          <div className="bill-img-modal" onClick={(e) => e.stopPropagation()}>
            <div className="bill-img-modal-head">
              <strong>{previewModal.filename}</strong>
              <button type="button" className="btn-secondary" onClick={() => setPreviewModal(null)}>
                Close
              </button>
            </div>
            <div className="bill-img-modal-body">
              {previewModal.isPdf ? (
                <iframe
                  src={previewModal.url}
                  title={previewModal.filename}
                  className="bill-img-modal-pdf"
                />
              ) : (
                <img src={previewModal.url} alt={previewModal.filename} className="bill-img-modal-img" />
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
};
