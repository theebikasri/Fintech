"""Helpers for emitting structured agent execution events."""


def emit_execution_event(event_sink, event_id, title, status, detail=""):
    if event_sink:
        event_sink({
            "id": event_id,
            "title": title,
            "status": status,
            "detail": detail,
        })