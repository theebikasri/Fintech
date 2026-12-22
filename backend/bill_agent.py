"""
FinGuard AI - Bill Agent
Specialist Agent responsible for Utility Bills (Electricity, Water, Gas, Broadband, etc.).
Uses RAG (FAISS + gemini-embedding-001) for history retrieval and Python Tools for calculation & memory persistence.
"""

import re
import logging
from typing import Optional
from rag import FinGuardRAG
from tools import get_previous_bill, calculate_bill_change, save_bill, normalize_bill_category
from calculations import format_inr
from execution_events import emit_execution_event

logger = logging.getLogger(__name__)

class BillAgent:
    def __init__(self, rag_engine: Optional[FinGuardRAG] = None, gemini_service=None):
        self.rag_engine = rag_engine or FinGuardRAG()
        self.gemini_service = gemini_service

    def process(self, task_data: dict, event_sink=None) -> dict:
        """
        Processes a bill analysis task sent by the Supervisor Agent.
        
        Expected task_data:
        {
            "task": "analyze_bill",
            "query": "My electricity bill this month is ₹2430",
            "parsed_bills": [...] # optional pre-extracted bill objects from Supervisor
        }
        """
        query = task_data.get("query", "")
        user_id = task_data.get("user_id")
        print(f"\n[BILL AGENT] Task received: \"{query}\"")
        
        execution_logs = []
        execution_logs.append(f"[BILL AGENT] Task received")

        # 1. Query RAG only for the category being analyzed.
        print(f"[BILL AGENT] Querying RAG")
        execution_logs.append(f"[BILL AGENT] Querying RAG")
        # 2. Extract bills to process
        bills_to_process = task_data.get("parsed_bills", [])
        
        if not bills_to_process:
            # Fallback extraction from text if not pre-parsed
            utility_keywords = ["electricity", "water", "gas", "broadband", "power", "utility", "bill"]
            lines = query.splitlines()
            for line in lines:
                clean_line = line.strip()
                if any(uk in clean_line.lower() for uk in utility_keywords):
                    match_num = re.search(r"([A-Za-z\s]+)\s*₹?\s*(\d+(?:\,\d+)*)", clean_line)
                    if match_num:
                        b_name = match_num.group(1).replace("bill", "").strip() or "Electricity"
                        curr_amt = float(match_num.group(2).replace(",", ""))
                        bills_to_process.append({
                            "name": b_name.capitalize(),
                            "current_amount": curr_amt,
                            "previous_amount": None
                        })

        processed_bills = []
        retrieved_texts = []

        # 3. Process each bill using RAG context + Tools
        for bill_index, b in enumerate(bills_to_process):
            requested_name = b.get("name", "Electricity").strip()
            category = normalize_bill_category(requested_name)
            b_name = category.title() if category in {"electricity", "broadband", "water", "gas", "mobile", "dth"} else requested_name
            curr_amt = float(b.get("current_amount", 0) or 0)
            prev_amt = b.get("previous_amount")
            bill_month = b.get("month") or b.get("billing_month")
            provider = b.get("provider")
            comparison_label = b.get("comparison_label")

            rag_event_id = f"bill-rag-{bill_index}"
            emit_execution_event(event_sink, rag_event_id, "Retrieve historical bill records", "running", f"Searching FAISS for {b_name} records only.")
            retrieved_docs = self.rag_engine.search_relevant_records(
                query,
                top_k=5,
                category=category,
                exclude_amount=curr_amt,
                user_id=user_id,
            )
            bill_context = [document["text"] for document in retrieved_docs]
            retrieved_texts.extend(bill_context)
            # A. Find previous amount via RAG context, then the exact-category JSON store.
            if prev_amt is None or float(prev_amt) == 0:
                rag_found_amt = None
                for rt in bill_context:
                    num_match = re.search(r"₹\s*(\d+(?:,\d+)*(?:\.\d+)?)", rt)
                    if num_match:
                        rag_found_amt = float(num_match.group(1).replace(",", ""))
                        break

                if rag_found_amt is not None:
                    prev_amt = rag_found_amt
                    execution_logs.append(f"[BILL AGENT] Found historical {b_name} bill in RAG context: ₹{format_inr(prev_amt)}")
                    emit_execution_event(event_sink, rag_event_id, "Retrieve historical bill records", "completed", f"Matched {len(bill_context)} {category} record(s): {', '.join(bill_context)}")
                else:
                    emit_execution_event(event_sink, rag_event_id, "Retrieve historical bill records", "completed", f"No matching {category} FAISS history found.")
                    lookup_event_id = f"bill-lookup-{bill_index}"
                    emit_execution_event(event_sink, lookup_event_id, "Python tool: get_previous_bill", "running", f"Looking up exact {category} category in bills.json.")
                    tool1_res = get_previous_bill(b_name, user_id=user_id)
                    if tool1_res.get("found") and tool1_res.get("amount") is not None:
                        prev_amt = float(tool1_res["amount"])
                        execution_logs.append(f"[TOOL] Previous {b_name} bill: ₹{format_inr(prev_amt)}")
                        db_context = f"Stored {category} bill: ₹{format_inr(prev_amt)} ({tool1_res.get('month')})."
                        retrieved_texts.append(db_context)
                        emit_execution_event(event_sink, lookup_event_id, "Python tool: get_previous_bill", "completed", db_context)
                    else:
                        prev_amt = None
                        no_history = f"No valid historical {category} bill record exists."
                        retrieved_texts.append(no_history)
                        emit_execution_event(event_sink, lookup_event_id, "Python tool: get_previous_bill", "completed", no_history)

            else:
                prev_amt = float(prev_amt)
                execution_logs.append(f"[TOOL] Previous {b_name} bill: ₹{format_inr(prev_amt)}")
                emit_execution_event(event_sink, rag_event_id, "Use supplied bill comparison", "completed", f"Previous amount was explicitly supplied: ₹{format_inr(prev_amt)}.")

            tool2_res = None
            if prev_amt is not None:
                calculation_event_id = f"bill-calculation-{bill_index}"
                emit_execution_event(event_sink, calculation_event_id, "Python tool: calculate_bill_change", "running", f"Comparing ₹{format_inr(prev_amt)} with ₹{format_inr(curr_amt)}.")
                tool2_res = calculate_bill_change(prev_amt, curr_amt)
                execution_logs.append(f"[TOOL] Difference: {tool2_res['difference_formatted']}")
                execution_logs.append(f"[TOOL] Percentage change: {tool2_res['percentage_formatted']}")
                emit_execution_event(event_sink, calculation_event_id, "Python tool: calculate_bill_change", "completed", f"Difference {tool2_res['difference_formatted']}; change {tool2_res['percentage_formatted']}.")

            # C. Persist the latest user-provided bill for future comparisons.
            print(f"[BILL AGENT] Calling tool: save_bill(\"{b_name}\", {curr_amt})")
            save_event_id = f"bill-save-{bill_index}"
            emit_execution_event(event_sink, save_event_id, "Python tool: save_bill", "running", f"Saving latest {category} amount ₹{format_inr(curr_amt)}.")
            save_result = save_bill(category, curr_amt, month=bill_month, user_id=user_id)
            execution_logs.append(f"[TOOL] Bill saved" if save_result.get("success") else "[TOOL] Bill save failed")
            emit_execution_event(event_sink, save_event_id, "Python tool: save_bill", "completed" if save_result.get("success") else "failed", f"{category.title()} record {'saved' if save_result.get('success') else 'could not be saved'}.")

            # D. Save new record into RAG FAISS Vector Database
            month_part = f" for {bill_month}" if bill_month else ""
            provider_part = f" ({provider})" if provider else ""
            new_rag_text = f"{b_name} bill{month_part}{provider_part} was ₹{format_inr(curr_amt)}."
            print(f"[BILL AGENT] Storing new record in RAG: '{new_rag_text}'")
            rag_write_id = f"bill-rag-write-{bill_index}"
            emit_execution_event(event_sink, rag_write_id, "Store bill record in FAISS", "running", new_rag_text)
            added = self.rag_engine.add_record(
                new_rag_text,
                metadata={"category": category, "source": "user_submitted"},
                user_id=user_id,
            )
            execution_logs.append(f"[RAG] {'Stored new bill record' if added else 'Bill record already exists'}")
            emit_execution_event(event_sink, rag_write_id, "Store bill record in FAISS", "completed", "New record added." if added else "Duplicate record already existed; no additional vector added.")

            display_name = f"{b_name} ({provider})" if provider and provider.lower() not in b_name.lower() else b_name
            processed_bills.append({
                "name": display_name,
                "category": category,
                "provider": provider,
                "billing_month": bill_month,
                "comparison_label": comparison_label,
                "previous_amount": prev_amt,
                "current_amount": curr_amt,
                "previous_formatted": f"₹{format_inr(prev_amt)}" if prev_amt is not None else "No prior record",
                "current_formatted": f"₹{format_inr(curr_amt)}",
                "difference": tool2_res["difference"] if tool2_res else None,
                "difference_formatted": tool2_res["difference_formatted"] if tool2_res else "Not available",
                "percentage": tool2_res["percentage_change"] if tool2_res else None,
                "percentage_formatted": tool2_res["percentage_formatted"] if tool2_res else "Not available",
                "status": tool2_res["status"] if tool2_res else "No historical record",
                "flag": tool2_res["flag"] if tool2_res else None
            })

        print(f"[BILL AGENT] Returning result to Supervisor")
        execution_logs.append(f"[BILL AGENT] Returning result to Supervisor")

        return {
            "agent": "bill_agent",
            "status": "success",
            "result": {
                "bill_changes": processed_bills,
                "retrieved_context": retrieved_texts,
                "agent_logs": execution_logs
            }
        }
