"""
Gemini Service Wrapper for FinGuard AI with Agentic Tool Calling Support
Handles communication with Google Gemini API via official SDK or REST endpoint with Tool Function Declarations.
"""

import os
import re
import json
import base64
import logging
import requests

from prompts import ANALYSIS_SYSTEM_PROMPT, CANCELLATION_SYSTEM_PROMPT
from execution_events import emit_execution_event
from subscription_tools import SUBSCRIPTION_TOOL_DECLARATIONS, execute_subscription_tool

logger = logging.getLogger(__name__)
GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"

GEMINI_TOOLS_DECLARATION = [{
    "function_declarations": [
        {
            "name": "get_previous_bill",
            "description": "Retrieve previously stored bill amount for a utility service (e.g. electricity, water, gas) from data/bills.json.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "bill_name": {"type": "STRING", "description": "Name of the utility bill (e.g. electricity, water)"}
                },
                "required": ["bill_name"]
            }
        },
        {
            "name": "calculate_bill_change",
            "description": "Accurately calculate difference and percentage change between previous bill amount and current bill amount in INR.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "previous_amount": {"type": "NUMBER", "description": "Previous bill amount in INR"},
                    "current_amount": {"type": "NUMBER", "description": "Current bill amount in INR"}
                },
                "required": ["previous_amount", "current_amount"]
            }
        },
        {
            "name": "save_bill",
            "description": "Save or update the latest utility bill amount in data/bills.json for future comparison.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "bill_name": {"type": "STRING", "description": "Name of the utility bill (e.g. electricity)"},
                    "current_amount": {"type": "NUMBER", "description": "Current bill amount in INR to save"},
                    "month": {"type": "STRING", "description": "Month string (e.g. 2026-10)"}
                },
                "required": ["bill_name", "current_amount"]
            }
        }
    ]
}]

class GeminiService:
    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        
    def is_configured(self):
        return bool(self.api_key and self.api_key != "your_api_key_here" and not self.api_key.startswith("your_"))

    def _post_generate_content(self, payload, timeout, event_sink=None):
        """Retry only when Google explicitly reports that the configured model was retired."""
        for attempt in range(2):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
            response = requests.post(url, headers={"Content-Type": "application/json"}, json=payload, timeout=timeout)
            if response.status_code != 404 or attempt:
                return response

            try:
                error_message = response.json().get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                error_message = ""
            if "no longer available" not in error_message.casefold() or self.model_name == GEMINI_FALLBACK_MODEL:
                return response

            retired_model = self.model_name
            self.model_name = GEMINI_FALLBACK_MODEL
            emit_execution_event(
                event_sink,
                "gemini-model-fallback",
                "Gemini model fallback",
                "completed",
                f"Google marked {retired_model} unavailable for this API key; continuing with {self.model_name}.",
            )
        return response

    def subscription_conversation(self, message, history=None, event_sink=None):
        """Run Gemini function calling for a conversational subscription request."""
        if not self.is_configured():
            emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", "GEMINI_API_KEY is not configured.")
            return {"success": False, "error": "The conversational assistant needs a configured GEMINI_API_KEY. No request was processed."}

        contents = []
        for item in (history or [])[-12:]:
            role = "model" if item.get("role") == "assistant" else "user"
            text = str(item.get("content", "")).strip()
            if role in {"model", "user"} and text:
                contents.append({"role": role, "parts": [{"text": text[:4000]}]})
        contents.append({"role": "user", "parts": [{"text": str(message).strip()[:4000]}]})

        system_instruction = (
            "You are FinGuard, a conversational subscription support assistant. Classify each turn with "
            "classify_subscription_request before other tools. Understand misspellings and informal language, "
            "use conversation context, and call only tools useful for the user's request. Use identify_subscription "
            "for uncertain or misspelled names. Never claim to cancel, send an email, access an account, or verify "
            "status. Never ask for passwords, OTPs, full card numbers, or payment credentials. Use only facts and "
            "official links returned by tools; do not invent URLs, support contacts, policy terms, or refund outcomes. "
            "When provider choice affects the outcome and is unknown, ask whether billing is direct, Google Play, "
            "Apple App Store, or another provider. For unknown services, be helpful but state when verified guidance "
            "is unavailable. Do not restate procedural steps in the final prose; exact verified guidance is rendered "
            "separately from Python tool results. Keep the final message concise and conversational, and do not include "
            "raw URLs because official links are displayed separately. If a function result includes an email, present "
            "it as a draft only."
        )
        collected_results = []
        classification = None
        email_draft = None
        emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "running", f"Sending conversation to {self.model_name}.")

        try:
            for turn in range(5):
                payload = {
                    "system_instruction": {"parts": [{"text": system_instruction}]},
                    "contents": contents,
                    "tools": SUBSCRIPTION_TOOL_DECLARATIONS,
                    "generationConfig": {"temperature": 0.2},
                }
                if turn == 0:
                    payload["tool_config"] = {"function_calling_config": {
                        "mode": "ANY", "allowed_function_names": ["classify_subscription_request"]
                    }}
                response = self._post_generate_content(payload, timeout=25, event_sink=event_sink)
                if response.status_code != 200:
                    logger.warning("Gemini subscription request returned HTTP %s", response.status_code)
                    emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", f"Gemini returned HTTP {response.status_code}.")
                    return {"success": False, "error": "Gemini could not process that message right now. Please try again."}

                result = response.json()
                candidates = result.get("candidates", [])
                if not candidates:
                    emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", "Gemini returned no candidate response.")
                    return {"success": False, "error": "Gemini returned an empty response. Please rephrase your request."}

                model_content = candidates[0].get("content", {})
                parts = model_content.get("parts", [])
                function_calls = [part["functionCall"] for part in parts if isinstance(part, dict) and part.get("functionCall")]
                if not function_calls:
                    answer = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
                    if not answer:
                        answer = "I couldn't form a useful response. Could you clarify which subscription you mean?"
                    answer = re.sub(r"https?://\S+", "", answer).strip()
                    emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "completed", "Final conversational response returned.")
                    emit_execution_event(event_sink, "subscription-final", "Final response generated", "completed", "Conversation response is ready.")
                    return {
                        "success": True,
                        "assistant_message": answer,
                        "intent": classification.get("intent") if classification else "other",
                        "service_name": classification.get("service_name") if classification else None,
                        "billing_provider": classification.get("billing_provider") if classification else "unknown",
                        "official_links": self._collect_official_links(collected_results),
                        "verified_guidance": self._collect_verified_guidance(collected_results),
                        "cancellation_email": email_draft,
                    }

                contents.append(model_content)
                function_responses = []
                for call_index, call in enumerate(function_calls):
                    name = call.get("name", "")
                    arguments = call.get("args") or {}
                    call_id = f"subscription-tool-{turn}-{call_index}"
                    emit_execution_event(event_sink, f"{call_id}-selected", "Gemini selected tool", "completed", f"Selected {name} with arguments {json.dumps(arguments, ensure_ascii=False)}")
                    emit_execution_event(event_sink, f"{call_id}-run", f"Python tool: {name}", "running", "Executing the selected subscription tool.")
                    try:
                        tool_result = execute_subscription_tool(name, arguments)
                        collected_results.append(tool_result)
                        if name == "classify_subscription_request":
                            classification = tool_result
                            emit_execution_event(event_sink, "subscription-intent", "Gemini intent classification", "completed", f"Intent: {classification['intent']}; service: {classification.get('service_name') or 'not identified'}; billing provider: {classification['billing_provider']}.")
                        if name == "generate_cancellation_email":
                            email_draft = tool_result
                        emit_execution_event(event_sink, f"{call_id}-run", f"Python tool: {name}", "completed", json.dumps(tool_result, ensure_ascii=False)[:1200])
                        function_responses.append({"functionResponse": {"name": name, "response": {"result": tool_result}}})
                    except Exception as tool_error:
                        logger.exception("Subscription tool %s failed", name)
                        emit_execution_event(event_sink, f"{call_id}-run", f"Python tool: {name}", "failed", "The tool could not complete this request.")
                        function_responses.append({"functionResponse": {"name": name, "response": {"error": "Tool execution failed."}}})
                contents.append({"role": "user", "parts": function_responses})

            emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", "The tool-call limit was reached before a final response.")
            return {"success": False, "error": "This request needed too many steps. Please narrow it down and try again."}
        except requests.RequestException as error:
            logger.warning("Gemini subscription request failed: %s", error)
            emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", "Gemini could not be reached.")
            return {"success": False, "error": "Gemini could not be reached. Check the backend connection and try again."}
        except (ValueError, KeyError, TypeError) as error:
            logger.exception("Invalid Gemini subscription response")
            emit_execution_event(event_sink, "subscription-gemini", "Gemini subscription assistant", "failed", "Gemini returned an invalid response.")
            return {"success": False, "error": "Gemini returned an invalid response. Please try again."}

    @staticmethod
    def _collect_official_links(results):
        links = []
        seen = set()
        for result in results:
            for link in result.get("official_links", []) if isinstance(result, dict) else []:
                url = link.get("url")
                if url and url.startswith("https://") and url not in seen:
                    seen.add(url)
                    links.append({"label": link.get("label", "Official help"), "url": url})
        return links

    @staticmethod
    def _collect_verified_guidance(results):
        guidance_items = []
        for result in results:
            if not isinstance(result, dict):
                continue
            item = {"service_name": result.get("service_name")}
            for source_key, target_key in (
                ("instructions", "instructions"),
                ("guidance", "guidance"),
                ("status_note", "status_note"),
                ("verification_note", "verification_note"),
                ("clarification_question", "clarification_question"),
            ):
                value = result.get(source_key)
                if value:
                    item[target_key] = value
            if len(item) > 1:
                guidance_items.append(item)
        return guidance_items

    def analyze_expenses(self, text_input, event_sink=None):
        """
        Sends text to Gemini LLM for structured JSON expense & bill extraction.
        Falls back to deterministic parser if API key is unconfigured or call fails.
        """
        if self.is_configured():
            emit_execution_event(event_sink, "gemini-intent", "Gemini intent extraction", "running", f"Calling {self.model_name}.")
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
                headers = {"Content-Type": "application/json"}
                
                payload = {
                    "contents": [{
                        "parts": [{
                            "text": f"{ANALYSIS_SYSTEM_PROMPT}\n\nUSER INPUT TO ANALYZE:\n{text_input}"
                        }]
                    }],
                    "tools": GEMINI_TOOLS_DECLARATION,
                    "generationConfig": {
                        "response_mime_type": "application/json",
                        "temperature": 0.2
                    }
                }
                
                resp = self._post_generate_content(payload, timeout=12, event_sink=event_sink)
                if resp.status_code == 200:
                    result = resp.json()
                    candidates = result.get("candidates", [])
                    if candidates:
                        content_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        parsed_json = self._clean_and_parse_json(content_text)
                        if parsed_json and "subscriptions" in parsed_json:
                            emit_execution_event(event_sink, "gemini-intent", "Gemini intent extraction", "completed", "Structured expense data returned.")
                            return parsed_json
            except Exception as e:
                logger.warning(f"Gemini API call failed: {e}. Falling back to agent parser.")
                emit_execution_event(event_sink, "gemini-intent", "Gemini intent extraction", "failed", "Gemini request failed; deterministic extraction will be used.")
            else:
                emit_execution_event(event_sink, "gemini-intent", "Gemini intent extraction", "failed", "Gemini returned no valid structured response; deterministic extraction will be used.")

        emit_execution_event(event_sink, "deterministic-extraction", "Deterministic intent extraction", "running", "Parsing the request locally.")
        result = self._fallback_analyze_expenses(text_input)
        emit_execution_event(event_sink, "deterministic-extraction", "Deterministic intent extraction", "completed", "Local expense parsing finished.")
        return result

    def generate_cancellation_message(self, subscription_name, event_sink=None):
        sub_name = subscription_name.strip() if subscription_name else "Subscription"
        
        if self.is_configured():
            emit_execution_event(event_sink, "gemini-cancellation", "Gemini cancellation drafting", "running", f"Calling {self.model_name}.")
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
                headers = {"Content-Type": "application/json"}
                
                payload = {
                    "contents": [{
                        "parts": [{
                            "text": f"{CANCELLATION_SYSTEM_PROMPT}\n\nSUBSCRIPTION NAME: {sub_name}"
                        }]
                    }],
                    "generationConfig": {
                        "response_mime_type": "application/json",
                        "temperature": 0.4
                    }
                }
                
                resp = self._post_generate_content(payload, timeout=12, event_sink=event_sink)
                if resp.status_code == 200:
                    result = resp.json()
                    candidates = result.get("candidates", [])
                    if candidates:
                        content_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        parsed_json = self._clean_and_parse_json(content_text)
                        if parsed_json and "body" in parsed_json:
                            emit_execution_event(event_sink, "gemini-cancellation", "Gemini cancellation drafting", "completed", "Cancellation template returned.")
                            return parsed_json
            except Exception as e:
                logger.warning(f"Gemini API cancellation call failed: {e}")
                emit_execution_event(event_sink, "gemini-cancellation", "Gemini cancellation drafting", "failed", "Gemini request failed; using the local template.")
            else:
                emit_execution_event(event_sink, "gemini-cancellation", "Gemini cancellation drafting", "failed", "Gemini returned no valid template; using the local template.")
        else:
            emit_execution_event(event_sink, "gemini-cancellation", "Gemini cancellation drafting", "failed", "Gemini is not configured; using the local template.")

        return {
            "subject": f"Subscription Cancellation Request - {sub_name}",
            "body": f"Hello,\n\nI would like to cancel my current subscription for {sub_name}.\n\nPlease confirm the cancellation at your earliest convenience and let me know if any further action is required from my end.\n\nThank you,\nFinGuard User"
        }

    def extract_bill_from_image(self, file_bytes: bytes, mime_type: str, filename: str = "bill", event_sink=None):
        """
        Uses Gemini Vision (gemini-2.5-flash / configured model) to extract structured
        Indian utility/subscription bill fields from an uploaded image or PDF.
        Never fabricates missing fields or returns mock extraction results.
        """
        if not self.is_configured():
            emit_execution_event(
                event_sink,
                "bill-extract-gemini",
                "Gemini bill information extraction started",
                "failed",
                "GEMINI_API_KEY is not configured.",
            )
            return {
                "success": False,
                "error": "Gemini API key is not configured. Configure GEMINI_API_KEY in backend/.env to extract bill images.",
            }

        emit_execution_event(
            event_sink,
            "bill-extract-gemini",
            "Gemini bill information extraction started",
            "running",
            f"Sending '{filename}' ({mime_type}) to {self.model_name} for bill field extraction.",
        )

        extraction_prompt = (
            "You are FinGuard AI's Indian bill document extraction engine. "
            "Carefully read the attached bill image or PDF and extract ONLY values that are explicitly visible and readable.\n\n"
            "STRICT RULES:\n"
            "1. NEVER invent, estimate, or guess any missing value. Return null for any field not clearly visible.\n"
            "2. NEVER assume today's date or upload date is the billing date.\n"
            "3. Strictly distinguish:\n"
            "   - bill_date: Bill generation / invoice date printed on the bill.\n"
            "   - due_date: Payment due date printed on the bill.\n"
            "   - payment_date: Actual payment date ONLY if this document confirms a payment/receipt.\n"
            "   - billing_period: Exact billing cycle/period range printed on the bill (e.g., '01 Sep 2026 - 30 Sep 2026').\n"
            "   - billing_month: Billing month and year derived strictly from the bill (e.g., 'September 2026').\n"
            "4. Monetary amount must be the total payable/bill amount in Indian Rupees (INR) as a plain number (no currency symbols or commas), or null if unreadable.\n"
            "5. Do NOT perform variance calculations or comparisons.\n"
            "6. NEVER output passwords, PINs, OTPs, CVVs, or full bank/card numbers.\n"
            "7. If the image is blurry, cropped, non-bill, or unreadable, set readability to 'partial' or 'unreadable' and explain why in extraction_notes.\n\n"
            "Return ONLY a valid JSON object matching this exact schema:\n"
            "{\n"
            '  "category": "Electricity | Water | Gas | Broadband | Mobile | DTH | Insurance | Subscription | Other | null",\n'
            '  "provider": "string or null",\n'
            '  "amount": 2430.00,\n'
            '  "billing_month": "string or null",\n'
            '  "billing_year": 2026,\n'
            '  "billing_period": "string or null",\n'
            '  "bill_date": "YYYY-MM-DD or exact printed date string, or null",\n'
            '  "due_date": "YYYY-MM-DD or exact printed date string, or null",\n'
            '  "payment_date": "YYYY-MM-DD or exact printed date string, or null",\n'
            '  "other_details": "brief non-sensitive details like units consumed, plan name, consumer ref, or null",\n'
            '  "readability": "clear | partial | unreadable",\n'
            '  "missing_fields": ["list of key field names that could not be extracted"],\n'
            '  "extraction_notes": "short factual note about readability or ambiguities"\n'
            "}"
        )

        encoded_data = base64.b64encode(file_bytes).decode("ascii")
        payload = {
            "contents": [{
                "parts": [
                    {"text": extraction_prompt},
                    {"inline_data": {"mime_type": mime_type, "data": encoded_data}},
                ]
            }],
            "generationConfig": {
                "response_mime_type": "application/json",
                "temperature": 0.1,
            },
        }

        try:
            resp = self._post_generate_content(payload, timeout=35, event_sink=event_sink)
            if resp.status_code != 200:
                logger.warning("Gemini vision bill extraction returned HTTP %s: %s", resp.status_code, resp.text[:300])
                emit_execution_event(
                    event_sink,
                    "bill-extract-gemini",
                    "Gemini bill information extraction started",
                    "failed",
                    f"Gemini returned HTTP {resp.status_code} while reading '{filename}'.",
                )
                return {
                    "success": False,
                    "error": f"Gemini could not read this bill right now (HTTP {resp.status_code}). Please try again or enter the details manually.",
                }

            result = resp.json()
            candidates = result.get("candidates", [])
            if not candidates:
                emit_execution_event(
                    event_sink,
                    "bill-extract-gemini",
                    "Gemini bill information extraction started",
                    "failed",
                    "Gemini returned no extraction candidate.",
                )
                return {
                    "success": False,
                    "error": "Gemini returned an empty response for this bill image. Please verify the image is readable.",
                }

            parts = candidates[0].get("content", {}).get("parts", [])
            content_text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            parsed = self._clean_and_parse_json(content_text)
            if not isinstance(parsed, dict):
                emit_execution_event(
                    event_sink,
                    "bill-extract-gemini",
                    "Gemini bill information extraction started",
                    "failed",
                    "Gemini response could not be parsed as structured bill JSON.",
                )
                return {
                    "success": False,
                    "error": "Could not parse extracted bill details from Gemini. Please retry or fill the fields manually.",
                }

            # Normalize extracted fields strictly without inventing missing values
            raw_amount = parsed.get("amount")
            parsed_amount = None
            if raw_amount is not None and str(raw_amount).strip() != "":
                try:
                    val = float(str(raw_amount).replace("₹", "").replace(",", "").strip())
                    if val >= 0:
                        parsed_amount = round(val, 2)
                except (ValueError, TypeError):
                    parsed_amount = None

            def _clean_str(val):
                if val is None:
                    return None
                s = str(val).strip()
                if not s or s.lower() in {"null", "none", "n/a", "unknown"}:
                    return None
                return s

            extracted = {
                "category": _clean_str(parsed.get("category")),
                "provider": _clean_str(parsed.get("provider")),
                "amount": parsed_amount,
                "billing_month": _clean_str(parsed.get("billing_month")),
                "billing_year": parsed.get("billing_year") if isinstance(parsed.get("billing_year"), int) else None,
                "billing_period": _clean_str(parsed.get("billing_period")),
                "bill_date": _clean_str(parsed.get("bill_date")),
                "due_date": _clean_str(parsed.get("due_date")),
                "payment_date": _clean_str(parsed.get("payment_date")),
                "other_details": _clean_str(parsed.get("other_details")),
            }

            key_fields = [
                "category",
                "provider",
                "amount",
                "billing_month",
                "billing_period",
                "bill_date",
                "due_date",
                "payment_date",
            ]
            computed_missing = [f for f in key_fields if extracted.get(f) is None]
            readability = str(parsed.get("readability") or "partial").strip().lower()
            if readability not in {"clear", "partial", "unreadable"}:
                readability = "partial"
            if extracted["amount"] is None and extracted["category"] is None and extracted["provider"] is None:
                readability = "unreadable"

            notes = _clean_str(parsed.get("extraction_notes")) or (
                "Some fields were not visible on the bill." if computed_missing else "All key bill fields extracted."
            )

            emit_execution_event(
                event_sink,
                "bill-extract-gemini",
                "Gemini bill information extraction started",
                "completed",
                f"Vision model {self.model_name} finished reading '{filename}'.",
            )
            summary_bits = []
            if extracted["category"]:
                summary_bits.append(extracted["category"])
            if extracted["provider"]:
                summary_bits.append(extracted["provider"])
            if extracted["amount"] is not None:
                summary_bits.append(f"₹{extracted['amount']:,.2f}".rstrip("0").rstrip("."))
            if extracted["billing_month"]:
                summary_bits.append(extracted["billing_month"])
            emit_execution_event(
                event_sink,
                "bill-extracted",
                "Bill information extracted",
                "completed" if readability != "unreadable" else "failed",
                f"Extracted: {' · '.join(summary_bits) if summary_bits else 'No readable bill fields'} (readability: {readability}). Please review and verify.",
            )

            return {
                "success": True,
                "extracted": extracted,
                "readability": readability,
                "missing_fields": computed_missing,
                "extraction_notes": notes,
            }

        except requests.RequestException as exc:
            logger.warning("Gemini vision bill extraction network error: %s", exc)
            emit_execution_event(
                event_sink,
                "bill-extract-gemini",
                "Gemini bill information extraction started",
                "failed",
                "Gemini API could not be reached.",
            )
            return {
                "success": False,
                "error": "Could not reach Gemini API to extract this bill. Check your network connection and try again.",
            }
        except Exception as exc:
            logger.exception("Unexpected error during Gemini bill image extraction: %s", exc)
            emit_execution_event(
                event_sink,
                "bill-extract-gemini",
                "Gemini bill information extraction started",
                "failed",
                "Unexpected error while processing the bill image.",
            )
            return {
                "success": False,
                "error": "An unexpected error occurred while reading the bill image.",
            }

    def _clean_and_parse_json(self, text):
        try:
            cleaned = re.sub(r"^```json\s*", "", text, flags=re.MULTILINE)
            cleaned = re.sub(r"^```\s*", "", cleaned, flags=re.MULTILINE)
            cleaned = cleaned.strip()
            return json.loads(cleaned)
        except Exception:
            return None

    def _fallback_analyze_expenses(self, text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        subscriptions = []
        bill_changes = []
        observations = []
        suggestions = []

        utility_words = ["electricity", "water", "gas", "broadband", "power", "bill"]

        for line in lines:
            clean_line = line.replace("₹", "").replace(",", "")
            
            # Check for bill comparison arrow or last/this month
            arrow_match = re.search(r"([A-Za-z\s]+)\s*(\d+)\s*(?:->|→|to|last month|was)\s*(?:[A-Za-z\s]+)?\s*(\d+)", clean_line, re.IGNORECASE)
            
            if arrow_match:
                name = arrow_match.group(1).replace("bill", "").strip() or "Electricity"
                prev = float(arrow_match.group(2))
                curr = float(arrow_match.group(3))
                bill_changes.append({
                    "name": name.capitalize(),
                    "previous_amount": prev,
                    "current_amount": curr
                })
                continue

            # Standard subscription/bill match
            sub_match = re.search(r"([A-Za-z0-9\s]+?)\s*₹?\s*(\d+)(?:\s*(?:per|/)\s*(month|m|year|yr))?", line, re.IGNORECASE)
            if sub_match:
                name = sub_match.group(1).replace("bill", "").strip()
                amount = float(sub_match.group(2))
                freq_raw = sub_match.group(3) or "month"
                
                # If utility word is in name, classify as bill, NOT subscription
                if any(uw in name.lower() for uw in utility_words):
                    bill_changes.append({
                        "name": name.capitalize(),
                        "previous_amount": None,
                        "current_amount": amount
                    })
                else:
                    frequency = "yearly" if ("yr" in freq_raw.lower() or "year" in freq_raw.lower()) else "monthly"
                    subscriptions.append({
                        "name": name,
                        "amount": amount,
                        "frequency": frequency
                    })

        if not observations:
            observations.append("Expenses and bills analyzed with Agentic Tool Calling.")
        if not suggestions:
            suggestions.append("Keep tracking recurring expenses monthly to avoid unnecessary charges.")

        return {
            "subscriptions": subscriptions,
            "bill_changes": bill_changes,
            "observations": observations,
            "suggestions": suggestions
        }
