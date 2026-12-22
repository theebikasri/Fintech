"""
FinGuard AI - Supervisor Agent
Main Coordinator Agent responsible for orchestrating the Multi-Agent System:
Supervisor Agent -> Bill Agent & Subscription Agent -> Tools & RAG -> Supervisor Synthesis -> Final UI Response.
"""

import logging
import re
from datetime import datetime
from typing import Any
from gemini_service import GeminiService
from rag import FinGuardRAG
from bill_agent import BillAgent
from subscription_agent import SubscriptionAgent
from tools import normalize_bill_category
from calculations import format_inr
from execution_events import emit_execution_event

logger = logging.getLogger(__name__)

class SupervisorAgent:
    def __init__(self):
        self.gemini_service = GeminiService()
        self.rag_engine = FinGuardRAG()
        
        # Instantiate Specialist Agents
        self.bill_agent = BillAgent(rag_engine=self.rag_engine, gemini_service=self.gemini_service)
        self.subscription_agent = SubscriptionAgent(rag_engine=self.rag_engine, gemini_service=self.gemini_service)

    def process_user_request(self, user_text: str, event_sink=None, user_id=None) -> dict:
        """
        Orchestrates Multi-Agent Communication workflow.
        """
        text = user_text.strip()
        print(f"\n[SUPERVISOR] User request received: \"{text}\"")

        execution_logs = []
        execution_logs.append(f"[SUPERVISOR] User request received")

        # Step 1: Use Gemini Service for Natural Language Parsing
        emit_execution_event(event_sink, "supervisor-analysis", "Supervisor analyzing user intent", "running", "Extracting subscriptions, bills, observations, and suggestions.")
        parsed_nlu = self.gemini_service.analyze_expenses(text, event_sink=event_sink)
        emit_execution_event(event_sink, "supervisor-analysis", "Supervisor analyzing user intent", "completed", "Intent extraction finished.")
        
        raw_subs = parsed_nlu.get("subscriptions", [])
        raw_bills = parsed_nlu.get("bill_changes", [])
        obs = parsed_nlu.get("observations", [])
        sug = parsed_nlu.get("suggestions", [])

        # Filter Utility Bills out of Subscriptions (Strict Data Rule)
        utility_keywords = ["electricity", "water", "gas", "broadband", "power", "utility", "bill"]
        filtered_subs = []
        for s in raw_subs:
            name = s.get("name", "").lower()
            if not any(uk in name for uk in utility_keywords):
                filtered_subs.append(s)
            else:
                if not any(b.get("name", "").lower() in name for b in raw_bills):
                    raw_bills.append({
                        "name": s.get("name", "Bill"),
                        "current_amount": s.get("amount", 0),
                        "previous_amount": None
                    })

        has_bills = len(raw_bills) > 0 or any(uk in text.lower() for uk in utility_keywords)
        has_subs = len(filtered_subs) > 0

        # Step 2: Supervisor Task Decision
        bill_result: dict[str, Any] = {"bill_changes": [], "retrieved_context": []}
        sub_result: dict[str, Any] = {"subscriptions": [], "monthly_total": 0}

        # A. Dispatch to Bill Agent if bill tasks identified
        if has_bills:
            print(f"[SUPERVISOR] Task identified: BILL_ANALYSIS")
            execution_logs.append(f"[SUPERVISOR] Task identified: BILL_ANALYSIS")
            emit_execution_event(event_sink, "bill-task", "Task identified", "completed", "BILL_ANALYSIS")
            
            print(f"[SUPERVISOR] Sending task to Bill Agent")
            execution_logs.append(f"[SUPERVISOR] Sending task to Bill Agent")
            emit_execution_event(event_sink, "bill-delegation", "Task delegated to Bill Agent", "running", "Processing identified utility bills.")

            task_payload = {
                "task": "analyze_bill",
                "query": text,
                "parsed_bills": raw_bills,
                "user_id": user_id,
            }
            
            bill_agent_resp: dict[str, Any] = self.bill_agent.process(task_payload, event_sink=event_sink)
            
            if bill_agent_resp.get("status") == "success":
                res: dict[str, Any] = bill_agent_resp.get("result", {})
                bill_result = res
                execution_logs.extend(res.get("agent_logs", []))
                emit_execution_event(event_sink, "bill-delegation", "Task delegated to Bill Agent", "completed", "Bill analysis finished.")

        # B. Dispatch to Subscription Agent if subscription tasks identified
        if has_subs or not has_bills:
            print(f"[SUPERVISOR] Task identified: SUBSCRIPTION_ANALYSIS")
            execution_logs.append(f"[SUPERVISOR] Task identified: SUBSCRIPTION_ANALYSIS")
            emit_execution_event(event_sink, "subscription-task", "Task identified", "completed", "SUBSCRIPTION_ANALYSIS")
            
            print(f"[SUPERVISOR] Sending task to Subscription Agent")
            execution_logs.append(f"[SUPERVISOR] Sending task to Subscription Agent")
            emit_execution_event(event_sink, "subscription-delegation", "Task delegated to Subscription Agent", "running", "Processing detected recurring subscriptions.")

            task_payload = {
                "task": "analyze_subscriptions",
                "query": text,
                "parsed_subscriptions": filtered_subs,
                "user_id": user_id,
            }
            
            sub_agent_resp: dict[str, Any] = self.subscription_agent.process(task_payload, event_sink=event_sink)
            
            if sub_agent_resp.get("status") == "success":
                res: dict[str, Any] = sub_agent_resp.get("result", {})
                sub_result = res
                execution_logs.extend(res.get("agent_logs", []))
                emit_execution_event(event_sink, "subscription-delegation", "Task delegated to Subscription Agent", "completed", "Subscription analysis finished.")

        # Step 3: Combine Agent Results
        print(f"[SUPERVISOR] Combining agent results")
        execution_logs.append(f"[SUPERVISOR] Combining agent results")

        processed_subs: list[Any] = sub_result.get("subscriptions", [])
        monthly_total_raw: float = float(sub_result.get("monthly_total", 0))
        processed_bills: list[Any] = bill_result.get("bill_changes", [])
        retrieved_ctx: list[Any] = bill_result.get("retrieved_context", [])

        print(f"[SUPERVISOR] Generating final response\n")
        execution_logs.append(f"[SUPERVISOR] Generating final response")
        emit_execution_event(event_sink, "final-response", "Final response generated", "completed", "Analysis results are ready.")

        # Build Financial Snapshot
        snapshot = {
            "monthly_recurring_raw": monthly_total_raw,
            "monthly_recurring_formatted": f"₹{format_inr(monthly_total_raw)}",
            "subscriptions_count": len(processed_subs),
            "changes_detected_count": len(processed_bills)
        }

        # Build Observations if empty
        if not obs:
            obs = ["Multi-agent communication workflow executed successfully."]
            if processed_bills:
                b = processed_bills[0]
                obs.append(f"{b['name']} bill changed by {b['difference_formatted']} ({b['percentage_formatted']}).")
            if monthly_total_raw > 0:
                obs.append(f"Total recurring monthly subscriptions stand at ₹{format_inr(monthly_total_raw)}.")

        return {
            "success": True,
            "task_type": "expense_analysis",
            "analysis": {
                "snapshot": snapshot,
                "subscriptions": processed_subs,
                "bill_changes": processed_bills,
                "observations": obs,
                "suggestions": sug,
                "retrieved_context": retrieved_ctx,
                "agent_logs": execution_logs
            }
        }

    @staticmethod
    def _bill_sort_key(bill: dict[str, Any], fallback_index: int) -> tuple:
        """Compute chronological sort key from actual bill dates (never upload date unless no bill date exists)."""
        month_names = {
            "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
            "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
            "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
            "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
        }

        bill_date_raw = str(bill.get("bill_date") or "").strip()
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
            if bill_date_raw:
                try:
                    dt = datetime.strptime(bill_date_raw, fmt)
                    return (0, dt.year, dt.month, dt.day, fallback_index)
                except ValueError:
                    pass

        month_raw = str(bill.get("billing_month") or "").strip().lower()
        year_val = bill.get("billing_year")
        try:
            year_int = int(year_val) if year_val else None
        except (ValueError, TypeError):
            year_int = None

        if month_raw:
            iso_ym = re.match(r"^(20\d{2})-(\d{1,2})$", month_raw)
            if iso_ym:
                return (1, int(iso_ym.group(1)), int(iso_ym.group(2)), 1, fallback_index)
            yr_match = re.search(r"(20\d{2}|19\d{2})", month_raw)
            parsed_yr = int(yr_match.group(1)) if yr_match else (year_int or 2026)
            for name, m_num in month_names.items():
                if re.search(rf"\b{name}\b", month_raw):
                    return (1, parsed_yr, m_num, 1, fallback_index)

        ts = str(bill.get("upload_timestamp") or bill.get("stored_timestamp") or "")
        return (2, 9999, 12, 31, fallback_index, ts)

    def analyze_selected_bills(self, selected_bills: list[dict[str, Any]], event_sink=None, user_id=None) -> dict:
        """
        Analyze ONLY the user-selected bills (stored, newly uploaded+verified, or combined)
        using the existing BillAgent, SubscriptionAgent, FAISS RAG, and Python calculation tools.
        """
        if not selected_bills:
            return {"success": False, "error": "Please select at least one verified bill to analyze."}

        execution_logs = ["[SUPERVISOR] Selective bill image analysis started"]
        summary_labels = [
            f"{b.get('category', 'Bill')} ₹{format_inr(b.get('amount'))}"
            + (f" ({b.get('billing_month')})" if b.get("billing_month") else "")
            for b in selected_bills
        ]
        emit_execution_event(
            event_sink,
            "selected-bills-prepared",
            "Selected bills prepared for analysis",
            "completed",
            f"Analyzing {len(selected_bills)} explicitly selected bill(s): {', '.join(summary_labels)}.",
        )

        # Separate recurring subscriptions from utility/service bills
        selected_subs = []
        grouped_bills: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for idx, bill in enumerate(selected_bills):
            category_raw = str(bill.get("category") or "Other").strip()
            amount = float(bill.get("amount", 0) or 0)
            if category_raw.lower() == "subscription":
                selected_subs.append({
                    "name": bill.get("provider") or bill.get("other_details") or "Subscription",
                    "amount": amount,
                    "frequency": "monthly",
                })
            else:
                norm_cat = normalize_bill_category(category_raw)
                grouped_bills.setdefault(norm_cat, []).append((idx, bill))

        parsed_bills_for_agent = []
        query_parts = []
        for norm_cat, indexed_items in grouped_bills.items():
            # Sort multiple selected bills in the same category chronologically
            ordered = sorted(indexed_items, key=lambda pair: self._bill_sort_key(pair[1], pair[0]))
            bills_in_cat = [item[1] for item in ordered]

            if len(bills_in_cat) == 1:
                b = bills_in_cat[0]
                label_name = str(b.get("category") or norm_cat.title()).strip()
                parsed_bills_for_agent.append({
                    "name": label_name,
                    "current_amount": float(b["amount"]),
                    "previous_amount": None,
                    "month": b.get("billing_month"),
                    "provider": b.get("provider"),
                })
                query_parts.append(f"{label_name} bill ₹{format_inr(b['amount'])}")
            else:
                # Compare consecutive chronologically ordered selected bills in Python via BillAgent
                for i in range(1, len(bills_in_cat)):
                    prev_b = bills_in_cat[i - 1]
                    curr_b = bills_in_cat[i]
                    label_name = str(curr_b.get("category") or norm_cat.title()).strip()
                    prev_period = prev_b.get("billing_month") or prev_b.get("bill_date") or "Earlier bill"
                    curr_period = curr_b.get("billing_month") or curr_b.get("bill_date") or "Later bill"
                    parsed_bills_for_agent.append({
                        "name": label_name,
                        "previous_amount": float(prev_b["amount"]),
                        "current_amount": float(curr_b["amount"]),
                        "month": curr_b.get("billing_month"),
                        "provider": curr_b.get("provider") or prev_b.get("provider"),
                        "comparison_label": f"{prev_period} → {curr_period}",
                    })
                    query_parts.append(
                        f"{label_name} bill {prev_period} ₹{format_inr(prev_b['amount'])} to {curr_period} ₹{format_inr(curr_b['amount'])}"
                    )

        bill_result: dict[str, Any] = {"bill_changes": [], "retrieved_context": []}
        sub_result: dict[str, Any] = {"subscriptions": [], "monthly_total": 0}

        if parsed_bills_for_agent:
            emit_execution_event(event_sink, "bill-task", "Task identified", "completed", "BILL_ANALYSIS")
            emit_execution_event(
                event_sink,
                "bill-delegation",
                "Task delegated to Bill Agent",
                "running",
                f"Processing {len(parsed_bills_for_agent)} selected bill comparison(s) with FAISS RAG and Python tools.",
            )
            task_payload = {
                "task": "analyze_bill",
                "query": "; ".join(query_parts),
                "parsed_bills": parsed_bills_for_agent,
                "user_id": user_id,
            }
            bill_agent_resp = self.bill_agent.process(task_payload, event_sink=event_sink)
            if bill_agent_resp.get("status") == "success":
                bill_result = bill_agent_resp.get("result", {})
                execution_logs.extend(bill_result.get("agent_logs", []))
                emit_execution_event(
                    event_sink,
                    "bill-delegation",
                    "Task delegated to Bill Agent",
                    "completed",
                    "Bill analysis finished.",
                )

        if selected_subs:
            emit_execution_event(event_sink, "subscription-task", "Task identified", "completed", "SUBSCRIPTION_ANALYSIS")
            emit_execution_event(
                event_sink,
                "subscription-delegation",
                "Task delegated to Subscription Agent",
                "running",
                f"Processing {len(selected_subs)} selected subscription bill(s).",
            )
            sub_agent_resp = self.subscription_agent.process(
                {
                    "task": "analyze_subscriptions",
                    "query": ", ".join(s["name"] for s in selected_subs),
                    "parsed_subscriptions": selected_subs,
                    "user_id": user_id,
                },
                event_sink=event_sink,
            )
            if sub_agent_resp.get("status") == "success":
                sub_result = sub_agent_resp.get("result", {})
                execution_logs.extend(sub_result.get("agent_logs", []))
                emit_execution_event(
                    event_sink,
                    "subscription-delegation",
                    "Task delegated to Subscription Agent",
                    "completed",
                    "Subscription analysis finished.",
                )

        processed_subs = sub_result.get("subscriptions", [])
        monthly_total_raw = float(sub_result.get("monthly_total", 0))
        processed_bills = bill_result.get("bill_changes", [])
        retrieved_ctx = bill_result.get("retrieved_context", [])

        # Compute total of selected bills for clear observation (deterministic Python sum)
        selected_bills_total = round(sum(float(b.get("amount", 0) or 0) for b in selected_bills), 2)
        if monthly_total_raw == 0 and selected_bills_total > 0 and not processed_subs:
            # Preserve snapshot compatibility: monthly_recurring stays 0 for utility bills
            pass

        snapshot = {
            "monthly_recurring_raw": monthly_total_raw,
            "monthly_recurring_formatted": f"₹{format_inr(monthly_total_raw)}",
            "subscriptions_count": len(processed_subs),
            "changes_detected_count": len(processed_bills),
        }

        observations = [
            f"Analyzed {len(selected_bills)} explicitly selected bill(s) totaling ₹{format_inr(selected_bills_total)}."
        ]
        suggestions = []
        for pb in processed_bills:
            period_note = f" ({pb['comparison_label']})" if pb.get("comparison_label") else ""
            if pb.get("status") == "No historical record":
                observations.append(
                    f"{pb['name']} bill is {pb['current_formatted']}. No prior historical record was found for comparison."
                )
            else:
                observations.append(
                    f"{pb['name']}{period_note}: {pb['previous_formatted']} → {pb['current_formatted']} "
                    f"({pb['difference_formatted']}, {pb['percentage_formatted']} — {pb['status']})."
                )
                if pb.get("flag") == "Worth checking":
                    suggestions.append(
                        f"Your {pb['name']} bill increased by {pb['difference_formatted']} ({pb['percentage_formatted']}). Review usage, tariff slabs, or extra charges."
                    )

        if not suggestions:
            suggestions.append("Store your verified monthly bills in the Bill Library to track future billing trends accurately.")

        emit_execution_event(
            event_sink,
            "final-response",
            "Final response generated",
            "completed",
            "Financial analysis completed for the selected bills.",
        )

        return {
            "success": True,
            "task_type": "expense_analysis",
            "analysis": {
                "snapshot": snapshot,
                "subscriptions": processed_subs,
                "bill_changes": processed_bills,
                "observations": observations,
                "suggestions": suggestions,
                "retrieved_context": retrieved_ctx,
                "agent_logs": execution_logs,
            },
        }
