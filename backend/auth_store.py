"""
FinGuard AI - Simple User Authentication & Per-User History Store
Handles secure password hashing (Werkzeug), unique user_id generation,
persistent JSON storage for users, and per-user analysis history isolation.
"""

import json
import logging
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from werkzeug.security import check_password_hash, generate_password_hash

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USER_ID_PATTERN = re.compile(r"^usr_[a-f0-9]{16,32}$")
UPPERCASE_RE = re.compile(r"[A-Z]")
LOWERCASE_RE = re.compile(r"[a-z]")
DIGIT_RE = re.compile(r"[0-9]")
SPECIAL_CHAR_RE = re.compile(r"[^A-Za-z0-9\s]")


def validate_strong_password(password: str) -> Optional[str]:
    """Enforce strong password rules on registration; returns an error message or None."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not UPPERCASE_RE.search(password):
        return "Password must include at least one uppercase letter."
    if not LOWERCASE_RE.search(password):
        return "Password must include at least one lowercase letter."
    if not DIGIT_RE.search(password):
        return "Password must include at least one numerical digit."
    if not SPECIAL_CHAR_RE.search(password):
        return "Password must include at least one special character."
    return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_or_create_secret_key(data_dir: Optional[str] = None) -> str:
    """Return FLASK_SECRET_KEY from env or a persisted local secret so sessions survive restarts."""
    env_key = os.getenv("FLASK_SECRET_KEY", "").strip()
    if env_key:
        return env_key
    target_dir = data_dir or DATA_DIR
    os.makedirs(target_dir, exist_ok=True)
    secret_path = os.path.join(target_dir, ".session_secret")
    if os.path.exists(secret_path):
        try:
            with open(secret_path, "r", encoding="utf-8") as f:
                saved = f.read().strip()
                if len(saved) >= 32:
                    return saved
        except OSError:
            pass
    generated = secrets.token_hex(32)
    try:
        with open(secret_path, "w", encoding="utf-8") as f:
            f.write(generated)
    except OSError as exc:
        logger.warning("Could not persist session secret: %s", exc)
    return generated


class AuthStore:
    """Thread-safe local JSON user store with Werkzeug password hashing."""

    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = data_dir or DATA_DIR
        self.users_path = os.path.join(self.data_dir, "users.json")
        self.history_dir = os.path.join(self.data_dir, "user_history")
        self._lock = threading.Lock()
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.history_dir, exist_ok=True)
        if not os.path.exists(self.users_path):
            self._write_json(self.users_path, [])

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
    def validate_user_id(user_id: Optional[str]) -> bool:
        return bool(isinstance(user_id, str) and USER_ID_PATTERN.match(user_id))

    @staticmethod
    def _public_user(user: dict[str, Any]) -> dict[str, Any]:
        return {
            "user_id": user["user_id"],
            "name": user["name"],
            "email": user["email"],
            "created_at": user.get("created_at"),
        }

    def register_user(
        self,
        name: str,
        email: str,
        password: str,
        confirm_password: Optional[str] = None,
    ) -> dict[str, Any]:
        clean_name = str(name or "").strip()
        clean_email = str(email or "").strip().lower()
        raw_password = str(password or "")

        if len(clean_name) < 2:
            return {"success": False, "error": "Please enter your name (at least 2 characters)."}
        if not EMAIL_PATTERN.match(clean_email):
            return {"success": False, "error": "Please enter a valid email address."}
        password_error = validate_strong_password(raw_password)
        if password_error:
            return {"success": False, "error": password_error}
        if confirm_password is not None and raw_password != str(confirm_password):
            return {"success": False, "error": "Passwords do not match."}

        with self._lock:
            users = self._read_json(self.users_path, [])
            if any(str(u.get("email", "")).lower() == clean_email for u in users):
                return {"success": False, "error": "An account with this email already exists."}

            user_id = f"usr_{uuid.uuid4().hex[:20]}"
            new_user = {
                "user_id": user_id,
                "name": clean_name[:120],
                "email": clean_email,
                "password_hash": generate_password_hash(raw_password),
                "created_at": _utc_now_iso(),
            }
            users.append(new_user)
            self._write_json(self.users_path, users)

        return {"success": True, "user": self._public_user(new_user)}

    def authenticate_user(self, email: str, password: str) -> dict[str, Any]:
        clean_email = str(email or "").strip().lower()
        raw_password = str(password or "")

        if not clean_email or not raw_password:
            return {"success": False, "error": "Please enter both email and password."}

        with self._lock:
            users = self._read_json(self.users_path, [])
            user = next(
                (u for u in users if str(u.get("email", "")).lower() == clean_email),
                None,
            )

        if not user or not check_password_hash(user.get("password_hash", ""), raw_password):
            return {"success": False, "error": "Invalid email or password."}

        return {"success": True, "user": self._public_user(user)}

    def get_user_by_id(self, user_id: Optional[str]) -> Optional[dict[str, Any]]:
        if not self.validate_user_id(user_id):
            return None
        with self._lock:
            users = self._read_json(self.users_path, [])
            user = next((u for u in users if u.get("user_id") == user_id), None)
        return self._public_user(user) if user else None

    # ------------------------------------------------------------------
    # Per-User Analysis & Subscription History Persistence
    # ------------------------------------------------------------------
    def _history_path(self, user_id: str) -> Optional[str]:
        if not self.validate_user_id(user_id):
            return None
        base_real = os.path.realpath(self.history_dir)
        target_real = os.path.realpath(os.path.join(base_real, f"{user_id}.json"))
        if not target_real.startswith(base_real + os.sep):
            return None
        return target_real

    def save_user_analysis(self, user_id: str, analysis: dict[str, Any], source: str = "text") -> None:
        """Persist a user's latest analysis snapshot, bill changes, and subscriptions."""
        path = self._history_path(user_id)
        if not path or not isinstance(analysis, dict):
            return
        entry = {
            "id": uuid.uuid4().hex[:16],
            "timestamp": _utc_now_iso(),
            "source": source,
            "analysis": {
                "snapshot": analysis.get("snapshot"),
                "subscriptions": analysis.get("subscriptions", []),
                "bill_changes": analysis.get("bill_changes", []),
                "observations": analysis.get("observations", []),
                "suggestions": analysis.get("suggestions", []),
            },
        }
        with self._lock:
            history = self._read_json(path, [])
            history.insert(0, entry)
            # Keep last 25 analysis runs per user
            self._write_json(path, history[:25])

    def get_user_history(self, user_id: str) -> list[dict[str, Any]]:
        path = self._history_path(user_id)
        if not path:
            return []
        with self._lock:
            return self._read_json(path, [])
