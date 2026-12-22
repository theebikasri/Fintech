import unittest

from subscription_tools import (
    generate_cancellation_email,
    get_cancellation_instructions,
    get_refund_guidance,
    identify_subscription,
)


class SubscriptionToolsTests(unittest.TestCase):
    def test_identifies_aliases_and_common_misspellings(self):
        self.assertEqual(identify_subscription("prime video")["service_name"], "Amazon Prime")
        self.assertEqual(identify_subscription("spotfy")["service_name"], "Spotify")

    def test_google_play_billing_uses_official_provider_guide(self):
        result = get_cancellation_instructions("Netflix", "google_play")
        self.assertEqual(result["billing_provider"], "Google Play")
        self.assertIn("support.google.com/googleplay", result["official_links"][0]["url"])

    def test_apple_billing_uses_apple_subscription_guide(self):
        result = get_cancellation_instructions("Apple Music", "apple_app_store")
        self.assertIn("support.apple.com", result["official_links"][0]["url"])
        self.assertIsNone(result["clarification_question"])

    def test_unknown_service_does_not_invent_steps_or_links(self):
        result = get_cancellation_instructions("A service not in the catalog", "direct")
        self.assertEqual(result["instructions"], [])
        self.assertEqual(result["official_links"], [])
        self.assertIn("won't guess", result["verification_note"])

    def test_unknown_billing_provider_prompts_for_clarification(self):
        result = get_refund_guidance("Spotify")
        self.assertIn("Who billed", result["clarification_question"])

    def test_email_is_a_draft_and_never_sent(self):
        result = generate_cancellation_email("Netflix", "I no longer use it")
        self.assertFalse(result["sent"])
        self.assertIn("I no longer use it", result["body"])
        self.assertIn("[Your name]", result["body"])


if __name__ == "__main__":
    unittest.main()