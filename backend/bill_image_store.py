"""
FinGuard AI - Bill Image Storage & Persistence Module
Manages temporary bill image uploads, validation, permanent local storage,
metadata persistence, duplicate detection, and synchronized deletion.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from calculations import format_inr

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
BILL_IMAGES_DIR = os.path.join(DATA_DIR, "bill_images")
TEMP_UPLOADS_DIR = os.path.join(DATA_DIR, "bill_uploads_tmp")
METADATA_FILE_PATH = os.path.join(DATA_DIR, "bill_images_metadata.json")
TEMP_META_FILE_PATH = os.path.join(TEMP_UPLOADS_DIR, "_uploads_index.json")

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

ID_PATTERN = re.compile(r"^[a-f0-9]{16,32}$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_original_filename(filename: str) -> str:
    base = os.path.basename(str(filename or "bill")).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._\-\s()]", "_", base)
    return cleaned[:160] or "bill"


def _detect_mime_from_bytes(header: bytes) -> Optional[str]:
    if len(header) >= 3 and header[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(header) >= 8 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 5 and header[:5] == b"%PDF-":
        return "application/pdf"
    return None


def _safe_resolve(base_dir: str, filename: str) -> Optional[str]:
    if not filename or os.path.basename(filename) != filename:
        return None
    base_real = os.path.realpath(base_dir)
    target_real = os.path.realpath(os.path.join(base_real, filename))
    if not target_real.startswith(base_real + os.sep):
        return None
    return target_real


def _normalize_text_key(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip().lower())


def _parse_amount(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        cleaned = str(value).replace("₹", "").replace(",", "").strip()
        parsed = float(cleaned)
        if parsed < 0:
            return None
        return round(parsed, 2)
    except (ValueError, TypeError):
        return None


def _extract_year_from_strings(*values: Any) -> Optional[int]:
    for val in values:
        if val is None:
            continue
        match = re.search(r"(20\d{2}|19\d{2})", str(val))
        if match:
            return int(match.group(1))
    return None


class BillImageStore:
    """Thread-safe local persistent store for bill images and metadata."""

    def __init__(
        self,
        data_dir: Optional[str] = None,
    ):
        self.data_dir = data_dir or DATA_DIR
        self.images_dir = os.path.join(self.data_dir, "bill_images")
        self.temp_dir = os.path.join(self.data_dir, "bill_uploads_tmp")
        self.metadata_path = os.path.join(self.data_dir, "bill_images_metadata.json")
        self.temp_index_path = os.path.join(self.temp_dir, "_uploads_index.json")
        self._lock = threading.Lock()
        os.makedirs(self.images_dir, exist_ok=True)
        os.makedirs(self.temp_dir, exist_ok=True)
        if not os.path.exists(self.metadata_path):
            self._write_json(self.metadata_path, [])
        if not os.path.exists(self.temp_index_path):
            self._write_json(self.temp_index_path, {})

    @staticmethod
    def _read_json(path: str, default: Any) -> Any:
        if not os.path.exists(path):
            return default
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            logger.error("Failed reading %s: %s", path, exc)
            return default

    @staticmethod
    def _write_json(path: str, data: Any) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)

    @staticmethod
    def validate_id(identifier: str) -> bool:
        return bool(isinstance(identifier, str) and ID_PATTERN.match(identifier))

    def validate_file_bytes(self, filename: str, content: bytes) -> dict[str, Any]:
        """Validate extension, file size, and actual file header magic bytes."""
        safe_name = _sanitize_original_filename(filename)
        _, ext = os.path.splitext(safe_name.lower())
        if ext not in ALLOWED_EXTENSIONS:
            return {
                "valid": False,
                "error": f"Unsupported file type '{ext or 'unknown'}'. Allowed: JPG, JPEG, PNG, WEBP, PDF.",
            }

        size = len(content)
        if size == 0:
            return {"valid": False, "error": "The uploaded file is empty."}
        if size > MAX_FILE_SIZE_BYTES:
            return {
                "valid": False,
                "error": f"File exceeds the maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
            }

        detected_mime = _detect_mime_from_bytes(content[:16])
        expected_mime = ALLOWED_EXTENSIONS[ext]
        if detected_mime is None:
            return {
                "valid": False,
                "error": "File appears corrupted or unreadable. Please upload a valid JPG, PNG, WEBP, or PDF bill.",
            }
        if detected_mime != expected_mime:
            # Allow mismatched image extension if magic bytes match another supported image format
            if detected_mime.startswith("image/") and expected_mime.startswith("image/"):
                expected_mime = detected_mime
            else:
                return {
                    "valid": False,
                    "error": f"File contents ({detected_mime}) do not match its extension ({ext}).",
                }

        return {
            "valid": True,
            "safe_filename": safe_name,
            "extension": ext,
            "mime_type": expected_mime,
            "size_bytes": size,
            "content_hash": hashlib.sha256(content).hexdigest(),
        }

    # ------------------------------------------------------------------
    # Temporary Upload Staging (NOT permanently stored)
    # ------------------------------------------------------------------
    def stage_upload(self, filename: str, content: bytes, user_id: Optional[str] = None) -> dict[str, Any]:
        validation = self.validate_file_bytes(filename, content)
        if not validation["valid"]:
            return {"success": False, "error": validation["error"], "filename": filename}

        upload_id = uuid.uuid4().hex[:24]
        stored_name = f"{upload_id}{validation['extension']}"
        target_path = _safe_resolve(self.temp_dir, stored_name)
        if not target_path:
            return {"success": False, "error": "Invalid storage target.", "filename": filename}

        with self._lock:
            with open(target_path, "wb") as f:
                f.write(content)

            temp_index = self._read_json(self.temp_index_path, {})
            record = {
                "upload_id": upload_id,
                "user_id": user_id,
                "original_filename": validation["safe_filename"],
                "temp_filename": stored_name,
                "mime_type": validation["mime_type"],
                "size_bytes": validation["size_bytes"],
                "content_hash": validation["content_hash"],
                "uploaded_at": _utc_now_iso(),
            }
            temp_index[upload_id] = record
            self._write_json(self.temp_index_path, temp_index)

            stored_records = self._filter_by_user(self._read_json(self.metadata_path, []), user_id)
            duplicate = self._find_duplicate_by_hash(stored_records, validation["content_hash"])

        return {
            "success": True,
            "upload": {
                **record,
                "preview_url": f"/api/bill-images/uploads/{upload_id}/file",
                "duplicate_of": self._format_bill_response(duplicate) if duplicate else None,
            },
        }

    def get_staged_upload(self, upload_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        if not self.validate_id(upload_id):
            return None
        with self._lock:
            temp_index = self._read_json(self.temp_index_path, {})
            record = temp_index.get(upload_id)
        if not record:
            return None
        if user_id is not None and record.get("user_id") != user_id:
            return None
        file_path = _safe_resolve(self.temp_dir, record.get("temp_filename", ""))
        if not file_path or not os.path.exists(file_path):
            return None
        return {**record, "file_path": file_path}

    def remove_staged_upload(self, upload_id: str, user_id: Optional[str] = None) -> bool:
        if not self.validate_id(upload_id):
            return False
        with self._lock:
            temp_index = self._read_json(self.temp_index_path, {})
            existing = temp_index.get(upload_id)
            if not existing:
                return False
            if user_id is not None and existing.get("user_id") != user_id:
                return False
            record = temp_index.pop(upload_id, None)
            self._write_json(self.temp_index_path, temp_index)
        if not record:
            return False
        file_path = _safe_resolve(self.temp_dir, record.get("temp_filename", ""))
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError as exc:
                logger.warning("Failed removing temp upload %s: %s", file_path, exc)
        return True

    # ------------------------------------------------------------------
    # Permanent Stored Bill Library
    # ------------------------------------------------------------------
    @staticmethod
    def _filter_by_user(records: list[dict], user_id: Optional[str]) -> list[dict]:
        if user_id is None:
            return records
        return [rec for rec in records if rec.get("user_id") == user_id]
    def _find_duplicate_by_hash(self, records: list[dict], content_hash: str) -> Optional[dict]:
        for rec in records:
            if rec.get("content_hash") and rec.get("content_hash") == content_hash:
                return rec
        return None

    def _find_duplicate_by_metadata(self, records: list[dict], bill_data: dict[str, Any]) -> Optional[dict]:
        cat = _normalize_text_key(bill_data.get("category"))
        prov = _normalize_text_key(bill_data.get("provider"))
        amt = _parse_amount(bill_data.get("amount"))
        month = _normalize_text_key(bill_data.get("billing_month"))
        bill_date = _normalize_text_key(bill_data.get("bill_date"))
        if not cat or amt is None:
            return None
        for rec in records:
            if (
                _normalize_text_key(rec.get("category")) == cat
                and rec.get("amount") == amt
                and _normalize_text_key(rec.get("provider")) == prov
                and (
                    (month and _normalize_text_key(rec.get("billing_month")) == month)
                    or (bill_date and _normalize_text_key(rec.get("bill_date")) == bill_date)
                )
            ):
                return rec
        return None

    def _format_bill_response(self, rec: dict[str, Any]) -> dict[str, Any]:
        amount = rec.get("amount")
        return {
            **rec,
            "amount_formatted": f"₹{format_inr(amount)}" if amount is not None else "Not extracted",
            "file_url": f"/api/bill-images/{rec['bill_id']}/file",
        }

    def store_verified_bill(
        self,
        upload_id: str,
        bill_data: dict[str, Any],
        allow_duplicate: bool = False,
        user_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Permanently store a verified uploaded bill image and its metadata."""
        staged = self.get_staged_upload(upload_id, user_id=user_id)
        if not staged:
            return {"success": False, "error": "Uploaded bill image not found or expired. Please upload again."}

        category = str(bill_data.get("category") or "").strip()
        if not category:
            return {"success": False, "error": "Please specify a bill category before storing."}

        amount = _parse_amount(bill_data.get("amount"))
        if amount is None:
            return {"success": False, "error": "Please provide a valid INR bill amount before storing."}

        provider = str(bill_data.get("provider") or "").strip() or None
        billing_month = str(bill_data.get("billing_month") or "").strip() or None
        billing_period = str(bill_data.get("billing_period") or "").strip() or None
        bill_date = str(bill_data.get("bill_date") or "").strip() or None
        due_date = str(bill_data.get("due_date") or "").strip() or None
        payment_date = str(bill_data.get("payment_date") or "").strip() or None
        other_details = str(bill_data.get("other_details") or "").strip() or None
        billing_year = bill_data.get("billing_year") or _extract_year_from_strings(
            billing_month, bill_date, billing_period
        )

        with self._lock:
            records = self._read_json(self.metadata_path, [])
            user_records = self._filter_by_user(records, user_id)
            if not allow_duplicate:
                dup = self._find_duplicate_by_hash(user_records, staged["content_hash"])
                if not dup:
                    dup = self._find_duplicate_by_metadata(
                        user_records,
                        {
                            "category": category,
                            "provider": provider,
                            "amount": amount,
                            "billing_month": billing_month,
                            "bill_date": bill_date,
                        },
                    )
                if dup:
                    return {
                        "success": False,
                        "duplicate": True,
                        "error": f"This bill matches an already stored record ({dup.get('category')} - ₹{format_inr(dup.get('amount'))}).",
                        "existing_bill": self._format_bill_response(dup),
                    }

            bill_id = uuid.uuid4().hex[:24]
            _, ext = os.path.splitext(staged["temp_filename"])
            stored_filename = f"{bill_id}{ext}"
            dest_path = _safe_resolve(self.images_dir, stored_filename)
            if not dest_path:
                return {"success": False, "error": "Invalid permanent storage path."}

            shutil.copy2(staged["file_path"], dest_path)

            record = {
                "bill_id": bill_id,
                "user_id": user_id,
                "original_filename": staged["original_filename"],
                "stored_filename": stored_filename,
                "mime_type": staged["mime_type"],
                "size_bytes": staged["size_bytes"],
                "content_hash": staged["content_hash"],
                "category": category,
                "provider": provider,
                "amount": amount,
                "billing_month": billing_month,
                "billing_year": billing_year,
                "billing_period": billing_period,
                "bill_date": bill_date,
                "due_date": due_date,
                "payment_date": payment_date,
                "other_details": other_details,
                "upload_timestamp": staged.get("uploaded_at") or _utc_now_iso(),
                "stored_timestamp": _utc_now_iso(),
                "verification_status": "verified" if bill_data.get("verified", True) else "unverified",
            }
            records.insert(0, record)
            self._write_json(self.metadata_path, records)

            # Remove temp staged copy after permanent storage succeeds
            temp_index = self._read_json(self.temp_index_path, {})
            temp_index.pop(upload_id, None)
            self._write_json(self.temp_index_path, temp_index)
            try:
                if os.path.exists(staged["file_path"]):
                    os.remove(staged["file_path"])
            except OSError:
                pass

        return {"success": True, "bill": self._format_bill_response(record)}

    def list_stored_bills(self, user_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock:
            records = self._filter_by_user(self._read_json(self.metadata_path, []), user_id)
            valid_records = []
            for rec in records:
                file_path = _safe_resolve(self.images_dir, rec.get("stored_filename", ""))
                if file_path and os.path.exists(file_path):
                    valid_records.append(self._format_bill_response(rec))
            return valid_records

    def get_stored_bill(self, bill_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        if not self.validate_id(bill_id):
            return None
        with self._lock:
            records = self._read_json(self.metadata_path, [])
            for rec in records:
                if rec.get("bill_id") == bill_id:
                    if user_id is not None and rec.get("user_id") != user_id:
                        return None
                    file_path = _safe_resolve(self.images_dir, rec.get("stored_filename", ""))
                    if not file_path or not os.path.exists(file_path):
                        return None
                    return {**self._format_bill_response(rec), "file_path": file_path}
        return None

    def get_stored_bills_by_ids(
        self,
        bill_ids: list[str],
        user_id: Optional[str] = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Retrieve only the exact bill IDs requested by and owned by the user."""
        found = []
        missing = []
        seen = set()
        for bid in bill_ids:
            if not isinstance(bid, str) or bid in seen:
                continue
            seen.add(bid)
            rec = self.get_stored_bill(bid, user_id=user_id)
            if rec:
                found.append(rec)
            else:
                missing.append(bid)
        return found, missing

    def delete_stored_bill(self, bill_id: str, user_id: Optional[str] = None) -> dict[str, Any]:
        """Synchronously delete both the stored image file and its metadata record if owned by user."""
        if not self.validate_id(bill_id):
            return {"success": False, "error": "Invalid bill ID."}

        with self._lock:
            records = self._read_json(self.metadata_path, [])
            target = None
            remaining = []
            for rec in records:
                if rec.get("bill_id") == bill_id and (user_id is None or rec.get("user_id") == user_id):
                    target = rec
                else:
                    remaining.append(rec)
            if not target:
                return {"success": False, "error": "Stored bill not found."}

            file_path = _safe_resolve(self.images_dir, target.get("stored_filename", ""))
            if file_path and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except OSError as exc:
                    logger.error("Failed deleting stored file %s: %s", file_path, exc)
                    return {"success": False, "error": "Could not delete the stored bill file."}

            self._write_json(self.metadata_path, remaining)

        return {"success": True, "deleted_bill_id": bill_id, "deleted_record": target}
