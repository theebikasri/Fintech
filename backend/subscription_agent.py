"""
FinGuard AI - Subscription Agent
Specialist Agent responsible for Recurring Subscriptions (Netflix, Spotify, Prime, etc.).
Calculates monthly subscription totals and stores history into RAG FAISS.
"""

import re
import logging
from typing import Optional
from rag import FinGuardRAG
from calculations import calculate_monthly_total, format_inr
from execution_events import emit_execution_event

logger = logging.getLogger(__name__)

class SubscriptionAgent:
    def __init__(self, rag_engine: Optional[FinGuardRAG] = None, gemini_service=None):
        self.rag_engine = rag_engine or FinGuardRAG()
        self.gemini_service = gemini_service

    def process(self, task_data: dict, event_sink=None) -> dict:
        """
        Processes a subscription analysis task sent by the Supervisor Agent.
        
        Expected task_data:
        {
            "task": "analyze_subscriptions",
            "query": "I pay Netflix ₹649/month and Spotify ₹119/month",
            "parsed_subscriptions": [...] # optional pre-extracted subscription objects
        }
        """
        query = task_data.get("query", "")
        user_id = task_data.get("user_id")
        print(f"\n[SUBSCRIPTION AGENT] Task received: \"{query}\"")
        
        execution_logs = []
        execution_logs.append(f"[SUBSCRIPTION AGENT] Task received")

        subs_input = task_data.get("parsed_subscriptions", [])
        
        if not subs_input:
            # Simple fallback parser if not pre-extracted
            sub_matches = re.findall(r"([A-Za-z0-9\s]+?)\s*₹?\s*(\d+)", query)
            for m in sub_matches:
                name = m[0].strip()
                amt = float(m[1])
                if name and amt > 0:
                    subs_input.append({
                        "name": name.capitalize(),
                        "amount": amt,
                        "frequency": "monthly"
                    })

        formatted_subs = []
        for sub_index, sub in enumerate(subs_input):
            name = sub.get("name", "Subscription").strip()
            amt = float(sub.get("amount", 0) or 0)
            freq = sub.get("frequency", "monthly")

            print(f"[SUBSCRIPTION AGENT] {name} = ₹{format_inr(amt)}")
            execution_logs.append(f"[SUBSCRIPTION AGENT] {name} = ₹{format_inr(amt)}")

            formatted_subs.append({
                "name": name,
                "amount": amt,
                "amount_formatted": f"₹{format_inr(amt)}",
                "frequency": freq,
                "display": f"₹{format_inr(amt)}/{'month' if freq == 'monthly' else freq}"
            })

            # Store subscription record in RAG FAISS Vector Store
            rag_record = f"{name} subscription was ₹{int(amt)} per month."
            record_event_id = f"subscription-rag-write-{sub_index}"
            emit_execution_event(event_sink, record_event_id, "Store subscription record in FAISS", "running", rag_record)
            added = self.rag_engine.add_record(
                rag_record,
                metadata={"category": "subscription", "source": "user_submitted"},
                user_id=user_id,
            )
            emit_execution_event(event_sink, record_event_id, "Store subscription record in FAISS", "completed", "New record added." if added else "Duplicate record already existed; no additional vector added.")

        # Calculate monthly total using Python calculations engine
        emit_execution_event(event_sink, "subscription-total", "Python tool: calculate_monthly_total", "running", f"Summing {len(subs_input)} recurring payment(s).")
        monthly_total = calculate_monthly_total(subs_input)
        
        print(f"[SUBSCRIPTION AGENT] Monthly total = ₹{format_inr(monthly_total)}")
        execution_logs.append(f"[SUBSCRIPTION AGENT] Monthly total = ₹{format_inr(monthly_total)}")
        emit_execution_event(event_sink, "subscription-total", "Python tool: calculate_monthly_total", "completed", f"Monthly total: ₹{format_inr(monthly_total)}.")
        
        print(f"[SUBSCRIPTION AGENT] Returning result to Supervisor")
        execution_logs.append(f"[SUBSCRIPTION AGENT] Returning result to Supervisor")

        return {
            "agent": "subscription_agent",
            "status": "success",
            "result": {
                "subscriptions": formatted_subs,
                "monthly_total": monthly_total,
                "monthly_total_formatted": f"₹{format_inr(monthly_total)}",
                "agent_logs": execution_logs
            }
        }
