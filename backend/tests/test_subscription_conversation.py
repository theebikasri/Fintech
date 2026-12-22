import unittest
from unittest.mock import Mock, patch

from gemini_service import GeminiService


class FakeResponse:
    status_code = 200

    def __init__(self, content):
        self.content = content

    def json(self):
        return {"candidates": [{"content": self.content}]}


def function_response(name, arguments):
    return FakeResponse({"role": "model", "parts": [{"functionCall": {"name": name, "args": arguments}}]})


def text_response(text):
    return FakeResponse({"role": "model", "parts": [{"text": text}]})


class SubscriptionConversationTests(unittest.TestCase):
    def run_tool_flow(self, intent, service, provider, tool_name, tool_args, history=None):
        service_client = GeminiService()
        service_client.api_key = "unit-test-key"
        responses = [
            function_response("classify_subscription_request", {
                "intent": intent,
                "service_name": service,
                "billing_provider": provider,
            }),
            function_response(tool_name, tool_args),
            text_response("Here is the verified information for your request."),
        ]
        events = []
        with patch("gemini_service.requests.post", side_effect=responses) as post:
            result = service_client.subscription_conversation(
                "Please help with this subscription request.",
                history=history,
                event_sink=events.append,
            )
        self.assertTrue(result["success"], result)
        self.assertEqual(result["intent"], intent)
        self.assertTrue(any(event["title"] == "Gemini intent classification" for event in events))
        self.assertTrue(any(event["title"] == f"Gemini selected tool" and tool_name in event["detail"] for event in events))
        return result, events, post

    def test_netflix_cancellation_returns_verified_help(self):
        result, _, _ = self.run_tool_flow(
            "cancel_subscription", "Netflix", "unknown", "get_cancellation_instructions",
            {"service_name": "Netflix", "billing_provider": "unknown"},
        )
        self.assertTrue(any("help.netflix.com" in link["url"] for link in result["official_links"]))

    def test_spotify_misspelling_resolves_to_verified_guide(self):
        result, _, _ = self.run_tool_flow(
            "stop_auto_renewal", "spotfy", "direct", "get_cancellation_instructions",
            {"service_name": "spotfy", "billing_provider": "direct"},
        )
        self.assertTrue(any("support.spotify.com" in link["url"] for link in result["official_links"]))

    def test_amazon_prime_is_supported(self):
        result, _, _ = self.run_tool_flow(
            "cancel_subscription", "Amazon Prime", "direct", "get_cancellation_instructions",
            {"service_name": "Amazon Prime", "billing_provider": "direct"},
        )
        self.assertTrue(any("amazon.in" in link["url"] for link in result["official_links"]))

    def test_google_play_billing_uses_provider_instructions(self):
        result, _, _ = self.run_tool_flow(
            "cancel_subscription", "Netflix", "google_play", "get_cancellation_instructions",
            {"service_name": "Netflix", "billing_provider": "google_play"},
        )
        self.assertTrue(any("googleplay" in link["url"] for link in result["official_links"]))

    def test_apple_billing_uses_provider_instructions(self):
        result, _, _ = self.run_tool_flow(
            "cancel_subscription", "Apple Music", "apple_app_store", "get_cancellation_instructions",
            {"service_name": "Apple Music", "billing_provider": "apple_app_store"},
        )
        self.assertTrue(any("support.apple.com" in link["url"] for link in result["official_links"]))

    def test_refund_request_returns_cautious_provider_guidance(self):
        result, events, _ = self.run_tool_flow(
            "refund_request", "Google One", "google_play", "get_refund_guidance",
            {"service_name": "Google One", "billing_provider": "google_play"},
        )
        tool_result = next(event["detail"] for event in events if event["title"] == "Python tool: get_refund_guidance" and event["status"] == "completed")
        self.assertIn("does not guarantee", tool_result)
        self.assertTrue(any("googleplay" in link["url"] for link in result["official_links"]))

    def test_unexpected_charge_uses_charge_tool(self):
        result, _, _ = self.run_tool_flow(
            "unexpected_charge", "Unfamiliar Service", "unknown", "get_charge_guidance",
            {"service_name": "Unfamiliar Service", "billing_provider": "unknown"},
        )
        self.assertEqual(result["official_links"], [])

    def test_unknown_service_never_gets_a_guessed_link(self):
        result, _, _ = self.run_tool_flow(
            "cancel_subscription", "New Example App", "direct", "get_cancellation_instructions",
            {"service_name": "New Example App", "billing_provider": "direct"},
        )
        self.assertEqual(result["official_links"], [])

    def test_follow_up_context_is_sent_to_gemini(self):
        prior = [{"role": "user", "content": "I pay for Netflix through Google Play."},
                 {"role": "assistant", "content": "I can help with that."}]
        _, _, post = self.run_tool_flow(
            "cancel_subscription", "Netflix", "google_play", "get_cancellation_instructions",
            {"service_name": "Netflix", "billing_provider": "google_play"}, history=prior,
        )
        sent_contents = post.call_args_list[0].kwargs["json"]["contents"]
        self.assertEqual(sent_contents[0]["role"], "user")
        self.assertIn("Netflix through Google Play", sent_contents[0]["parts"][0]["text"])

    def test_cancellation_email_is_a_copyable_unsent_draft(self):
        result, _, _ = self.run_tool_flow(
            "cancellation_email", "Spotify", "direct", "generate_cancellation_email",
            {"service_name": "Spotify", "reason": "I no longer use it"},
        )
        self.assertFalse(result["cancellation_email"]["sent"])
        self.assertIn("I no longer use it", result["cancellation_email"]["body"])

    def test_retired_model_404_retries_with_supported_fallback(self):
        service_client = GeminiService()
        service_client.api_key = "unit-test-key"
        service_client.model_name = "gemini-2.5-flash"
        retired_response = Mock(status_code=404)
        retired_response.json.return_value = {"error": {"message": "This model is no longer available to new users."}}
        fallback_response = Mock(status_code=200)
        events = []

        with patch("gemini_service.requests.post", side_effect=[retired_response, fallback_response]) as post:
            response = service_client._post_generate_content({}, timeout=1, event_sink=events.append)

        self.assertIs(response, fallback_response)
        self.assertEqual(service_client.model_name, "gemini-3.5-flash-lite")
        self.assertIn("gemini-3.5-flash-lite", post.call_args_list[1].args[0])
        self.assertTrue(any(event["title"] == "Gemini model fallback" for event in events))


if __name__ == "__main__":
    unittest.main()