"""
FinGuard AI Flask Application Server
Exposes REST endpoints for expense analysis, cancellation message generation, and health check.
"""

import os
import logging
import json
import queue
import threading
import uuid
from functools import wraps
from datetime import datetime, timezone
from flask import Flask, request, jsonify, Response, stream_with_context, send_file, session, g
from flask_cors import CORS
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

from agent import FinGuardAgent
from auth_store import AuthStore, get_or_create_secret_key
from bill_image_store import BillImageStore, MAX_FILE_SIZE_BYTES
from calculations import format_inr
from tools import normalize_bill_category

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = get_or_create_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Enable CORS for React frontend requests with session cookies
CORS(app, resources={r"/api/*": {"origins": "*"}}, supports_credentials=True)

agent = FinGuardAgent()
auth_store = AuthStore()
bill_image_store = BillImageStore()
analysis_lock = threading.Lock()


def get_current_user():
    """Return the currently authenticated user dict or None."""
    uid = session.get("user_id")
    if not uid:
        return None
    return auth_store.get_user_by_id(uid)


def require_auth(view_func):
    """Protect routes so only authenticated users can access their own data."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({
                "success": False,
                "error": "Please log in to continue.",
                "auth_required": True,
            }), 401
        g.current_user = user
        return view_func(*args, **kwargs)
    return wrapped


# ==============================================================================
# Authentication & User Session Endpoints
# ==============================================================================

@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    data = request.get_json(silent=True) or {}
    result = auth_store.register_user(
        name=data.get("name", ""),
        email=data.get("email", ""),
        password=data.get("password", ""),
        confirm_password=data.get("confirm_password", ""),
    )
    if not result.get("success"):
        status_code = 409 if "already exists" in result.get("error", "").lower() else 400
        return jsonify(result), status_code

    user = result["user"]
    session.clear()
    session["user_id"] = user["user_id"]
    return jsonify({"success": True, "user": user}), 201


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True) or {}
    result = auth_store.authenticate_user(
        email=data.get("email", ""),
        password=data.get("password", ""),
    )
    if not result.get("success"):
        return jsonify(result), 401

    user = result["user"]
    session.clear()
    session["user_id"] = user["user_id"]
    return jsonify({"success": True, "user": user}), 200


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.clear()
    return jsonify({"success": True}), 200


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = get_current_user()
    if not user:
        return jsonify({"authenticated": False, "user": None}), 200
    return jsonify({"authenticated": True, "user": user}), 200


@app.route("/api/user/history", methods=["GET"])
@require_auth
def get_user_history():
    user_id = g.current_user["user_id"]
    history = auth_store.get_user_history(user_id)
    return jsonify({
        "success": True,
        "history": history,
        "latest_analysis": history[0]["analysis"] if history else None,
    }), 200

@app.route("/api/health", methods=["GET"])
def health_check():
    """
    Health check endpoint. Returns API status and Gemini configuration state.
    """
    return jsonify({
        "status": "ok",
        "service": "FinGuard AI Assistant",
        "currency": "INR (₹)",
        "gemini_configured": agent.gemini_service.is_configured()
    }), 200

@app.route("/api/analyze", methods=["POST"])
@require_auth
def analyze_expenses():
    """
    POST /api/analyze
    Analyzes user-provided text for subscriptions and bill changes.
    """
    try:
        user_id = g.current_user["user_id"]
        data = request.get_json() or {}
        text = data.get("text", "")
        
        if not text or not text.strip():
            return jsonify({
                "success": False,
                "error": "Please provide your subscription or bill text."
            }), 400

        result = agent.process_input(text, user_id=user_id)
        if result.get("success") and result.get("analysis"):
            auth_store.save_user_analysis(user_id, result["analysis"], source="text")
        return jsonify(result), 200

    except Exception as e:
        logger.error(f"Error in /api/analyze: {e}", exc_info=True)
        return jsonify({
            "success": False,
            "error": "We couldn't complete the analysis. Please check your connection and try again."
        }), 500

@app.route("/api/analyze/stream", methods=["POST"])
@require_auth
def analyze_expenses_stream():
    """Stream actual execution callbacks and the final analysis as server-sent events."""
    user_id = g.current_user["user_id"]
    data = request.get_json() or {}
    text = data.get("text", "")
    if not text or not text.strip():
        return jsonify({
            "success": False,
            "error": "Please provide your subscription or bill text."
        }), 400

    event_queue = queue.Queue()
    request_id = uuid.uuid4().hex
    event_sequence = 0

    def publish_event(event):
        nonlocal event_sequence
        event_sequence += 1
        event_queue.put({
            "kind": "execution",
            **event,
            "id": f"{request_id}:{event['id']}",
            "sequence": event_sequence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def run_analysis():
        try:
            with analysis_lock:
                result = agent.process_input(text, event_sink=publish_event, user_id=user_id)
            if result.get("success") and result.get("analysis"):
                auth_store.save_user_analysis(user_id, result["analysis"], source="text")
            event_queue.put({"kind": "result", "result": result})
        except Exception as error:
            logger.error("Error in streamed /api/analyze: %s", error, exc_info=True)
            publish_event({
                "id": "request-failed",
                "title": "Analysis failed",
                "status": "failed",
                "detail": "The analysis could not be completed. Check the backend logs for details.",
            })
            event_queue.put({
                "kind": "result",
                "result": {
                    "success": False,
                    "error": "We couldn't complete the analysis. Please check your connection and try again.",
                },
            })
        finally:
            event_queue.put(None)

    @stream_with_context
    def generate_events():
        threading.Thread(target=run_analysis, daemon=True).start()
        while True:
            event = event_queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    response = Response(generate_events(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response

@app.route("/api/cancellation-message", methods=["POST"])
@require_auth
def cancellation_message():
    """
    POST /api/cancellation-message
    Generates a professional cancellation email/letter template.
    """
    try:
        data = request.get_json() or {}
        sub_name = data.get("subscription", "")
        
        if not sub_name or not sub_name.strip():
            return jsonify({
                "success": False,
                "error": "Subscription name is required."
            }), 400

        result = agent.generate_cancellation(sub_name)
        return jsonify(result), 200

    except Exception as e:
        logger.error(f"Error in /api/cancellation-message: {e}", exc_info=True)
        return jsonify({
            "success": False,
            "error": "Could not generate cancellation message. Please try again."
        }), 500

@app.route("/api/subscription-assistant/stream", methods=["POST"])
@require_auth
def subscription_assistant_stream():
    """Stream Gemini tool-selection events and a conversational response."""
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    history = data.get("history", [])
    if not isinstance(message, str) or not message.strip():
        return jsonify({"success": False, "error": "Please enter a message about a subscription."}), 400
    if not isinstance(history, list):
        return jsonify({"success": False, "error": "Conversation history must be a list."}), 400

    event_queue = queue.Queue()
    request_id = uuid.uuid4().hex
    event_sequence = 0

    def publish_event(event):
        nonlocal event_sequence
        event_sequence += 1
        event_queue.put({
            "kind": "execution",
            **event,
            "id": f"{request_id}:{event['id']}",
            "sequence": event_sequence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def run_conversation():
        try:
            result = agent.gemini_service.subscription_conversation(message, history, event_sink=publish_event)
            event_queue.put({"kind": "result", "result": result})
        except Exception as error:
            logger.error("Error in subscription assistant: %s", error, exc_info=True)
            publish_event({
                "id": "subscription-request-failed",
                "title": "Subscription request failed",
                "status": "failed",
                "detail": "The request could not be completed. Check the backend logs for details.",
            })
            event_queue.put({
                "kind": "result",
                "result": {"success": False, "error": "We couldn't complete the subscription request. Please try again."},
            })
        finally:
            event_queue.put(None)

    @stream_with_context
    def generate_events():
        threading.Thread(target=run_conversation, daemon=True).start()
        while True:
            event = event_queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    response = Response(generate_events(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


# ==============================================================================
# Image-Based Bill Management Endpoints
# ==============================================================================

@app.route("/api/bill-images/upload", methods=["POST"])
@require_auth
def upload_bill_images():
    """
    POST /api/bill-images/upload
    Validates and stages one or more uploaded bill images/PDFs temporarily for the logged-in user.
    Does NOT permanently store them until user verifies and explicitly stores them.
    """
    user_id = g.current_user["user_id"]
    files = request.files.getlist("files")
    if not files:
        single = request.files.get("file")
        if single:
            files = [single]
    if not files:
        return jsonify({"success": False, "error": "Please select at least one bill image to upload."}), 400

    uploads = []
    errors = []
    for file_obj in files:
        filename = file_obj.filename or "bill"
        content = file_obj.read(MAX_FILE_SIZE_BYTES + 1)
        result = bill_image_store.stage_upload(filename, content, user_id=user_id)
        if result.get("success"):
            uploads.append(result["upload"])
        else:
            errors.append({"filename": filename, "error": result.get("error", "Invalid file.")})

    if not uploads and errors:
        return jsonify({
            "success": False,
            "error": errors[0]["error"],
            "uploads": [],
            "errors": errors,
        }), 400

    return jsonify({
        "success": True,
        "uploads": uploads,
        "errors": errors,
    }), 200


@app.route("/api/bill-images/uploads/<upload_id>/file", methods=["GET"])
@require_auth
def get_staged_bill_file(upload_id):
    """Serve a temporarily uploaded bill image/PDF for preview (owner only)."""
    user_id = g.current_user["user_id"]
    staged = bill_image_store.get_staged_upload(upload_id, user_id=user_id)
    if not staged:
        return jsonify({"success": False, "error": "Uploaded file not found."}), 404
    return send_file(staged["file_path"], mimetype=staged["mime_type"], as_attachment=False)


@app.route("/api/bill-images/uploads/<upload_id>", methods=["DELETE"])
@require_auth
def delete_staged_bill_file(upload_id):
    """Remove a temporarily uploaded bill image without affecting stored bills (owner only)."""
    user_id = g.current_user["user_id"]
    removed = bill_image_store.remove_staged_upload(upload_id, user_id=user_id)
    if not removed:
        return jsonify({"success": False, "error": "Uploaded file not found."}), 404
    return jsonify({"success": True, "upload_id": upload_id}), 200


@app.route("/api/bill-images/extract", methods=["POST"])
@require_auth
def extract_bill_image_sync():
    """Extract structured bill details from a staged upload using Gemini Vision (owner only)."""
    user_id = g.current_user["user_id"]
    data = request.get_json(silent=True) or {}
    upload_id = data.get("upload_id", "")
    staged = bill_image_store.get_staged_upload(upload_id, user_id=user_id)
    if not staged:
        return jsonify({"success": False, "error": "Uploaded bill image not found. Please upload again."}), 404

    with open(staged["file_path"], "rb") as f:
        file_bytes = f.read()

    result = agent.gemini_service.extract_bill_from_image(
        file_bytes=file_bytes,
        mime_type=staged["mime_type"],
        filename=staged["original_filename"],
    )
    status_code = 200 if result.get("success") else 502
    return jsonify({**result, "upload_id": upload_id}), status_code


@app.route("/api/bill-images/extract/stream", methods=["POST"])
@require_auth
def extract_bill_image_stream():
    """Stream real execution events while Gemini Vision extracts bill fields from a staged upload."""
    user_id = g.current_user["user_id"]
    data = request.get_json(silent=True) or {}
    upload_id = data.get("upload_id", "")
    staged = bill_image_store.get_staged_upload(upload_id, user_id=user_id)
    if not staged:
        return jsonify({"success": False, "error": "Uploaded bill image not found. Please upload again."}), 404

    event_queue = queue.Queue()
    request_id = uuid.uuid4().hex
    event_sequence = 0

    def publish_event(event):
        nonlocal event_sequence
        event_sequence += 1
        event_queue.put({
            "kind": "execution",
            **event,
            "id": f"{request_id}:{event['id']}",
            "sequence": event_sequence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def run_extraction():
        try:
            publish_event({
                "id": "bill-uploaded",
                "title": "Bill image uploaded",
                "status": "completed",
                "detail": f"File '{staged['original_filename']}' ({staged['size_bytes']:,} bytes) staged for extraction.",
            })
            publish_event({
                "id": "bill-validated",
                "title": "Image validation completed",
                "status": "completed",
                "detail": f"Verified {staged['mime_type']} file format and integrity.",
            })
            with open(staged["file_path"], "rb") as f:
                file_bytes = f.read()

            result = agent.gemini_service.extract_bill_from_image(
                file_bytes=file_bytes,
                mime_type=staged["mime_type"],
                filename=staged["original_filename"],
                event_sink=publish_event,
            )
            event_queue.put({"kind": "result", "result": {**result, "upload_id": upload_id}})
        except Exception as error:
            logger.error("Error in streamed bill extraction: %s", error, exc_info=True)
            publish_event({
                "id": "bill-extract-failed",
                "title": "Bill extraction failed",
                "status": "failed",
                "detail": "Could not extract bill details from the uploaded image.",
            })
            event_queue.put({
                "kind": "result",
                "result": {
                    "success": False,
                    "upload_id": upload_id,
                    "error": "Could not extract bill details. Please try again or enter values manually.",
                },
            })
        finally:
            event_queue.put(None)

    @stream_with_context
    def generate_events():
        threading.Thread(target=run_extraction, daemon=True).start()
        while True:
            event = event_queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    response = Response(generate_events(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


@app.route("/api/bill-images/store", methods=["POST"])
@require_auth
def store_verified_bill_image():
    """Permanently store a verified bill image and its metadata into the logged-in user's Bill Library."""
    user_id = g.current_user["user_id"]
    data = request.get_json(silent=True) or {}
    upload_id = data.get("upload_id", "")
    bill_data = data.get("bill_data") or {}
    allow_duplicate = bool(data.get("allow_duplicate", False))

    result = bill_image_store.store_verified_bill(
        upload_id=upload_id,
        bill_data=bill_data,
        allow_duplicate=allow_duplicate,
        user_id=user_id,
    )
    if not result.get("success"):
        status_code = 409 if result.get("duplicate") else 400
        return jsonify(result), status_code

    bill = result["bill"]
    # Index verified bill in FAISS scoped strictly to this user_id
    try:
        norm_cat = normalize_bill_category(bill.get("category", ""))
        month_part = f" for {bill['billing_month']}" if bill.get("billing_month") else ""
        provider_part = f" ({bill['provider']})" if bill.get("provider") else ""
        rag_text = f"{bill['category']} bill{month_part}{provider_part} was ₹{format_inr(bill['amount'])}."
        agent.supervisor.rag_engine.add_record(
            rag_text,
            metadata={"category": norm_cat, "source": "stored_bill_image", "bill_id": bill["bill_id"]},
            user_id=user_id,
        )
    except Exception as exc:
        logger.warning("Failed indexing stored bill %s in FAISS: %s", bill.get("bill_id"), exc)

    return jsonify(result), 201


@app.route("/api/bill-images", methods=["GET"])
@require_auth
def list_stored_bill_images():
    """Return all permanently stored bills belonging to the logged-in user."""
    user_id = g.current_user["user_id"]
    bills = bill_image_store.list_stored_bills(user_id=user_id)
    return jsonify({"success": True, "bills": bills, "count": len(bills)}), 200


@app.route("/api/bill-images/<bill_id>", methods=["GET"])
@require_auth
def get_stored_bill_image_detail(bill_id):
    """Return metadata for a single permanently stored bill (owner only)."""
    user_id = g.current_user["user_id"]
    bill = bill_image_store.get_stored_bill(bill_id, user_id=user_id)
    if not bill:
        return jsonify({"success": False, "error": "Stored bill not found."}), 404
    bill_clean = {k: v for k, v in bill.items() if k != "file_path"}
    return jsonify({"success": True, "bill": bill_clean}), 200


@app.route("/api/bill-images/<bill_id>/file", methods=["GET"])
@require_auth
def get_stored_bill_image_file(bill_id):
    """Serve the permanently stored bill image/PDF safely (owner only)."""
    user_id = g.current_user["user_id"]
    bill = bill_image_store.get_stored_bill(bill_id, user_id=user_id)
    if not bill:
        return jsonify({"success": False, "error": "Stored bill file not found."}), 404
    return send_file(bill["file_path"], mimetype=bill["mime_type"], as_attachment=False)


@app.route("/api/bill-images/<bill_id>", methods=["DELETE"])
@require_auth
def delete_stored_bill_image(bill_id):
    """Synchronously delete a permanently stored bill image and its metadata (owner only)."""
    user_id = g.current_user["user_id"]
    result = bill_image_store.delete_stored_bill(bill_id, user_id=user_id)
    if not result.get("success"):
        return jsonify(result), 404
    return jsonify({"success": True, "deleted_bill_id": bill_id}), 200


@app.route("/api/bill-images/analyze/stream", methods=["POST"])
@require_auth
def analyze_selected_bill_images_stream():
    """
    Stream execution events and analyze ONLY the bills explicitly selected by the logged-in user
    (stored bills owned by the user, newly uploaded verified bills, or a combination of both).
    """
    user_id = g.current_user["user_id"]
    data = request.get_json(silent=True) or {}
    selected_stored_ids = data.get("selected_stored_ids") or []
    selected_uploaded_bills = data.get("selected_uploaded_bills") or []

    if not isinstance(selected_stored_ids, list) or not isinstance(selected_uploaded_bills, list):
        return jsonify({"success": False, "error": "Invalid selection payload."}), 400
    if not selected_stored_ids and not selected_uploaded_bills:
        return jsonify({"success": False, "error": "Please select at least one bill to analyze."}), 400

    event_queue = queue.Queue()
    request_id = uuid.uuid4().hex
    event_sequence = 0

    def publish_event(event):
        nonlocal event_sequence
        event_sequence += 1
        event_queue.put({
            "kind": "execution",
            **event,
            "id": f"{request_id}:{event['id']}",
            "sequence": event_sequence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def run_selective_analysis():
        try:
            selected_bills = []

            # 1. Retrieve ONLY the explicitly requested stored bills owned by this user
            if selected_stored_ids:
                stored_bills, missing_ids = bill_image_store.get_stored_bills_by_ids(
                    selected_stored_ids,
                    user_id=user_id,
                )
                for idx, sb in enumerate(stored_bills):
                    sb_clean = {k: v for k, v in sb.items() if k != "file_path"}
                    selected_bills.append(sb_clean)
                    publish_event({
                        "id": f"stored-bill-retrieved-{idx}",
                        "title": "Stored bill retrieved",
                        "status": "completed",
                        "detail": f"Retrieved stored {sb_clean.get('category')} bill ({sb_clean.get('amount_formatted')}, {sb_clean.get('billing_month') or sb_clean.get('original_filename')}).",
                    })
                if missing_ids:
                    publish_event({
                        "id": "stored-bill-missing",
                        "title": "Stored bill lookup warning",
                        "status": "failed",
                        "detail": f"{len(missing_ids)} selected stored bill(s) could not be found.",
                    })

            # 2. Validate & include ONLY the explicitly selected uploaded bills
            for idx, ub in enumerate(selected_uploaded_bills):
                if not isinstance(ub, dict):
                    continue
                category = str(ub.get("category") or "").strip()
                raw_amt = ub.get("amount")
                try:
                    amt = round(float(str(raw_amt).replace("₹", "").replace(",", "").strip()), 2)
                except (ValueError, TypeError):
                    amt = None
                if not category or amt is None or amt < 0:
                    publish_event({
                        "id": f"uploaded-bill-invalid-{idx}",
                        "title": "Uploaded bill validation failed",
                        "status": "failed",
                        "detail": f"Skipped uploaded bill '{ub.get('original_filename') or 'Untitled'}': missing valid category or INR amount.",
                    })
                    continue

                selected_bills.append({
                    "category": category,
                    "provider": str(ub.get("provider") or "").strip() or None,
                    "amount": amt,
                    "billing_month": str(ub.get("billing_month") or "").strip() or None,
                    "billing_year": ub.get("billing_year"),
                    "billing_period": str(ub.get("billing_period") or "").strip() or None,
                    "bill_date": str(ub.get("bill_date") or "").strip() or None,
                    "due_date": str(ub.get("due_date") or "").strip() or None,
                    "payment_date": str(ub.get("payment_date") or "").strip() or None,
                    "other_details": str(ub.get("other_details") or "").strip() or None,
                    "source": "uploaded_verified",
                })
                publish_event({
                    "id": f"user-verified-{idx}",
                    "title": "User verification completed",
                    "status": "completed",
                    "detail": f"Confirmed uploaded {category} bill of ₹{format_inr(amt)}.",
                })

            if not selected_bills:
                event_queue.put({
                    "kind": "result",
                    "result": {
                        "success": False,
                        "error": "No valid verified bills were selected for analysis. Verify category and INR amount first.",
                    },
                })
                return

            with analysis_lock:
                result = agent.analyze_selected_bills(selected_bills, event_sink=publish_event, user_id=user_id)
            if result.get("success") and result.get("analysis"):
                auth_store.save_user_analysis(user_id, result["analysis"], source="bill_images")
            event_queue.put({"kind": "result", "result": result})

        except Exception as error:
            logger.error("Error in selective bill analysis: %s", error, exc_info=True)
            publish_event({
                "id": "selective-analysis-failed",
                "title": "Analysis failed",
                "status": "failed",
                "detail": "Selective bill analysis failed. Check backend logs for details.",
            })
            event_queue.put({
                "kind": "result",
                "result": {
                    "success": False,
                    "error": "Could not complete analysis for the selected bills. Please try again.",
                },
            })
        finally:
            event_queue.put(None)

    @stream_with_context
    def generate_events():
        threading.Thread(target=run_selective_analysis, daemon=True).start()
        while True:
            event = event_queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    response = Response(generate_events(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    logger.info(f"Starting FinGuard AI backend on port {port}...")
    app.run(host="0.0.0.0", port=port, debug=True)
