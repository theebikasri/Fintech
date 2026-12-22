"""
FinGuard AI - Central Agent Interface
Delegates requests to the SupervisorAgent to execute Multi-Agent Communication workflows.
"""

import re
import logging
from supervisor_agent import SupervisorAgent
from gemini_service import GeminiService
from execution_events import emit_execution_event

logger = logging.getLogger(__name__)

class FinGuardAgent:
    def __init__(self):
        self.supervisor = SupervisorAgent()
        self.gemini_service = GeminiService()

    def process_input(self, user_text: str, event_sink=None, user_id=None) -> dict:
        """
        Main entrypoint delegating to SupervisorAgent.
        """
        if not user_text or not user_text.strip():
            return {
                "success": False,
                "error": "Input text cannot be empty."
            }

        text = user_text.strip()
        emit_execution_event(event_sink, "request-received", "User request received", "completed", text)

        # Handle cancellation message requests directly
        cancellation_keywords = ["cancel", "cancellation", "write a cancellation", "unsubscribe", "stop subscription"]
        if any(kw in text.lower() for kw in cancellation_keywords):
            sub_name = re.sub(r"(?i)(cancel|cancellation|message|for|write|a|please|request|my)", "", text).strip() or "Subscription"
            emit_execution_event(event_sink, "task-type", "Task identified", "completed", "CANCELLATION")
            result = self.generate_cancellation(sub_name, event_sink=event_sink)
            emit_execution_event(event_sink, "final-response", "Final response generated", "completed", "Cancellation message is ready.")
            return result

        # Delegate expense and bill analysis to Supervisor Agent
        return self.supervisor.process_user_request(text, event_sink=event_sink, user_id=user_id)

    def analyze_selected_bills(self, selected_bills: list, event_sink=None, user_id=None) -> dict:
        """
        Analyze only the explicitly selected bills (stored, newly uploaded+verified, or combined).
        """
        return self.supervisor.analyze_selected_bills(selected_bills, event_sink=event_sink, user_id=user_id)

    def generate_cancellation(self, subscription_name: str, event_sink=None) -> dict:
        emit_execution_event(event_sink, "cancellation-generation", "Generating cancellation message", "running", subscription_name)
        res = self.gemini_service.generate_cancellation_message(subscription_name, event_sink=event_sink)
        emit_execution_event(event_sink, "cancellation-generation", "Generating cancellation message", "completed", "Cancellation template generated.")
        return {
            "success": True,
            "task_type": "cancellation_message",
            "cancellation": {
                "subscription_name": subscription_name,
                "subject": res.get("subject", f"Cancellation Request - {subscription_name}"),
                "body": res.get("body", "")
            }
        }
