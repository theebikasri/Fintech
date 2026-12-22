"""
FinGuard AI Agent Tools
Deterministic Python tools executed by the Agent during tool-calling workflows.
"""

import os
import json
import logging
import re
from datetime import datetime
from typing import Optional

from calculations import format_inr

logger = logging.getLogger(__name__)

BILLS_FILE_PATH = os.path.join(os.path.dirname(__file__), "data", "bills.json")
USER_BILLS_DIR = os.path.join(os.path.dirname(__file__), "data", "user_bills")
_SAFE_USER_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{4,64}$")


def _resolve_bills_path(user_id: Optional[str] = None) -> str:
    if not user_id:
        return BILLS_FILE_PATH
    if not _SAFE_USER_ID_RE.match(str(user_id)):
        raise ValueError("Invalid user_id")
    os.makedirs(USER_BILLS_DIR, exist_ok=True)
    base_real = os.path.realpath(USER_BILLS_DIR)
    target_real = os.path.realpath(os.path.join(base_real, f"{user_id}.json"))
    if not target_real.startswith(base_real + os.sep):
        raise ValueError("Invalid user_id path")
    return target_real


def normalize_bill_category(bill_name: str) -> str:
    """Normalize common service names without matching unrelated bill categories."""
    name = re.sub(r"\s+", " ", str(bill_name or "").strip().lower())
    if any(term in name for term in ("broadband", "internet", "fiber", "wifi")):
        return "broadband"
    if any(term in name for term in ("electricity", "electric", "power")):
        return "electricity"
    if "water" in name:
        return "water"
    if any(term in name for term in ("gas", "lpg")):
        return "gas"
    if any(term in name for term in ("mobile", "postpaid", "prepaid", "recharge", "telecom")):
        return "mobile"
    if "dth" in name or "cable" in name:
        return "dth"
    return name

def _load_bills_db(user_id: Optional[str] = None):
    """Helper to load bills memory JSON file (scoped to user_id when provided)."""
    path = _resolve_bills_path(user_id)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error reading bills DB: {e}")
        return {}

def _save_bills_db(data, user_id: Optional[str] = None):
    """Helper to save bills memory JSON file (scoped to user_id when provided)."""
    try:
        path = _resolve_bills_path(user_id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception as e:
        logger.error(f"Error writing to bills DB: {e}")
        return False


# ==========================================
# TOOL 1: get_previous_bill
# ==========================================
def get_previous_bill(bill_name: str, user_id: Optional[str] = None) -> dict:
    """
    TOOL 1: Retrieve previously stored bill amount from user-scoped bills store (or legacy data/bills.json).
    Example: get_previous_bill("electricity", user_id="usr_...") -> {"amount": 1850, "month": "2026-09"}
    """
    key = normalize_bill_category(bill_name)
    db = _load_bills_db(user_id=user_id)

    match_key = next((stored_key for stored_key in db if stored_key.lower() == key), None)
    if match_key is None:
        match_key = next(
            (stored_key for stored_key in db if normalize_bill_category(stored_key) == key),
            None,
        )
            
    if match_key and match_key in db:
        record = db[match_key]
        amount = record.get("last_amount")
        month = record.get("last_month", "2026-09")
        print(f"[TOOL] Previous {bill_name} bill: ₹{amount} ({month})")
        return {
            "found": True,
            "bill_name": match_key,
            "amount": amount,
            "month": month
        }
    
    print(f"[TOOL] No previous bill record found for '{bill_name}'")
    return {
        "found": False,
        "bill_name": key,
        "amount": None,
        "month": None
    }


# ==========================================
# TOOL 2: calculate_bill_change
# ==========================================
def calculate_bill_change(previous_amount: float, current_amount: float) -> dict:
    """
    TOOL 2: Accurately calculate the difference and percentage change between two bills.
    This calculation MUST be performed by Python, NOT Gemini LLM.
    Example: calculate_bill_change(1850, 2430)
    """
    prev = float(previous_amount)
    curr = float(current_amount)
    
    diff = round(curr - prev, 2)
    pct = round(((diff / prev) * 100.0), 2) if prev > 0 else 0.0
    
    is_increase = diff > 0
    diff_str = f"{'+' if is_increase else ''}₹{format_inr(abs(diff))}"
    pct_str = f"{'+' if is_increase else ''}{pct}%"

    print(f"[TOOL] Difference: {diff_str}")
    print(f"[TOOL] Percentage change: {pct_str}")

    return {
        "previous_amount": prev,
        "current_amount": curr,
        "difference": diff,
        "percentage_change": pct,
        "difference_formatted": diff_str,
        "percentage_formatted": pct_str,
        "status": "Increase" if is_increase else ("Decrease" if diff < 0 else "Unchanged"),
        "flag": "Worth checking" if is_increase and pct >= 5.0 else "Normal"
    }


# ==========================================
# TOOL 3: save_bill
# ==========================================
def save_bill(bill_name: str, current_amount: float, month: Optional[str] = None, user_id: Optional[str] = None) -> dict:
    """
    TOOL 3: Store the latest bill amount in user-scoped bills store (or legacy data/bills.json).
    Example: save_bill("electricity", 2430, "2026-10", user_id="usr_...")
    """
    key = str(bill_name).strip().lower()
    curr_month = month or datetime.now().strftime("%Y-%m")
    
    db = _load_bills_db(user_id=user_id)
    db[key] = {
        "last_amount": float(current_amount),
        "last_month": curr_month
    }
    _save_bills_db(db, user_id=user_id)
    
    print(f"[TOOL] Bill saved: {key} = ₹{current_amount} ({curr_month})")
    return {
        "success": True,
        "bill_name": key,
        "saved_amount": float(current_amount),
        "month": curr_month
    }
