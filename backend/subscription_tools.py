"""Verified, non-transactional subscription assistance tools."""

import difflib
import re


SERVICE_GUIDES = {
    "netflix": {
        "name": "Netflix",
        "aliases": ["netflix", "net flix"],
        "cancel_url": "https://help.netflix.com/en/node/407",
        "cancel_steps": [
            "Open Manage your membership, choose Cancel, then choose Finish Cancellation.",
            "Netflix says signing out or deleting the app does not cancel the membership.",
        ],
        "support_url": "https://help.netflix.com/en/node/41049",
    },
    "spotify": {
        "name": "Spotify",
        "aliases": ["spotify", "spotify premium"],
        "cancel_url": "https://support.spotify.com/in-en/article/cancel-premium/",
        "cancel_steps": [
            "Open your Spotify account page and select Cancel plan under Your plan or Manage your plan.",
            "Continue through the prompts until the confirmation message appears.",
            "If the plan is associated with a partner, use the partner's cancellation route shown in Payment.",
        ],
        "support_url": "https://support.spotify.com/in-en/article/refund-policy/",
        "charge_url": "https://support.spotify.com/in-en/article/charged-dont-use-premium/",
    },
    "amazon prime": {
        "name": "Amazon Prime",
        "aliases": ["amazon prime", "prime video", "amazon prime video", "prime"],
        "cancel_url": "https://www.amazon.in/gp/help/customer/display.html?nodeId=200507590",
        "cancel_steps": [
            "Open Amazon India Customer Service and choose Manage Prime to review the membership controls available to your account.",
        ],
    },
    "youtube premium": {
        "name": "YouTube Premium",
        "aliases": ["youtube premium", "youtube music premium", "yt premium"],
        "cancel_url": "https://support.google.com/youtube/answer/6308278?hl=en",
        "cancel_steps": [
            "Open YouTube paid memberships, choose Manage membership, then Deactivate and Continue to cancel.",
            "If Google Play or Apple bills you, cancel through that provider instead.",
        ],
    },
    "google one": {
        "name": "Google One",
        "aliases": ["google one", "google storage", "google drive storage"],
        "cancel_url": "https://support.google.com/googleone/answer/9056360?hl=en",
        "cancel_steps": [
            "Follow Google's Cancel your Google One membership help page. Review the storage and service effects before confirming.",
        ],
        "support_url": "https://support.google.com/googleone/answer/2736362?hl=en",
    },
    "canva": {"name": "Canva", "aliases": ["canva", "canva pro"]},
    "apple music": {"name": "Apple Music", "aliases": ["apple music"]},
    "swiggy": {"name": "Swiggy", "aliases": ["swiggy", "swiggy one"]},
    "zomato": {"name": "Zomato", "aliases": ["zomato", "zomato gold"]},
}

PROVIDER_GUIDES = {
    "google_play": {
        "name": "Google Play",
        "cancel_url": "https://support.google.com/googleplay/answer/7018481?hl=en",
        "refund_url": "https://support.google.com/googleplay/answer/2479637?hl=en",
        "steps": [
            "Open Google Play subscriptions, choose the subscription, select Manage, then Cancel subscription and follow the confirmation prompts.",
            "Google says access generally continues through the time already paid for.",
        ],
    },
    "apple_app_store": {
        "name": "Apple App Store",
        "cancel_url": "https://support.apple.com/en-us/118428",
        "refund_url": "https://support.apple.com/en-us/118223",
        "steps": [
            "On an Apple device, open Settings, tap your name, then Subscriptions; choose the subscription and tap Cancel Subscription.",
            "A missing Cancel button or an expiration notice can mean the subscription is already canceled.",
        ],
    },
}


def identify_subscription(service_name):
    """Resolve common aliases and misspellings without rejecting new services."""
    raw_name = re.sub(r"\s+", " ", str(service_name or "").strip())
    if not raw_name:
        return {"identified": False, "service_name": None, "needs_clarification": True}

    normalized = raw_name.casefold()
    aliases = {
        alias: guide["name"]
        for guide in SERVICE_GUIDES.values()
        for alias in guide["aliases"]
    }
    if normalized in aliases:
        return {"identified": True, "service_name": aliases[normalized], "matched_alias": normalized}

    match = difflib.get_close_matches(normalized, aliases.keys(), n=1, cutoff=0.78)
    if match:
        return {
            "identified": True,
            "service_name": aliases[match[0]],
            "matched_alias": match[0],
            "corrected_spelling": raw_name,
        }

    return {"identified": True, "service_name": raw_name, "verified_service_guide": False}


def _provider_name(billing_provider):
    provider = re.sub(r"[\s-]+", "_", str(billing_provider or "unknown").strip().casefold())
    aliases = {
        "google": "google_play",
        "play": "google_play",
        "googleplay": "google_play",
        "play_store": "google_play",
        "apple": "apple_app_store",
        "app_store": "apple_app_store",
        "apple_store": "apple_app_store",
        "direct_billing": "direct",
        "service_direct": "direct",
    }
    return aliases.get(provider, provider)


def get_cancellation_instructions(service_name, billing_provider="unknown"):
    identity = identify_subscription(service_name)
    name = identity.get("service_name")
    provider = _provider_name(billing_provider)

    if provider in PROVIDER_GUIDES:
        guide = PROVIDER_GUIDES[provider]
        return {
            "service_name": name,
            "billing_provider": guide["name"],
            "instructions": guide["steps"],
            "official_links": [{"label": f"{guide['name']} subscription help", "url": guide["cancel_url"]}],
            "clarification_question": None,
        }

    service_key = next(
        (key for key, guide in SERVICE_GUIDES.items() if guide["name"].casefold() == str(name).casefold()),
        None,
    )
    service_guide = SERVICE_GUIDES.get(service_key, {})
    direct_available = bool(service_guide.get("cancel_url"))
    result = {
        "service_name": name,
        "billing_provider": "Direct or not yet identified" if provider == "unknown" else str(billing_provider),
        "instructions": service_guide.get("cancel_steps", []),
        "official_links": (
            [{"label": f"{name} official cancellation help", "url": service_guide["cancel_url"]}]
            if direct_available else []
        ),
        "clarification_question": None,
    }

    if provider == "unknown":
        result["clarification_question"] = (
            "Was this subscription billed directly by the service, through Google Play, Apple, or another provider? "
            "The billing route can change where cancellation must be completed."
        )
    elif provider != "direct":
        result["clarification_question"] = (
            f"I don't have a verified cancellation route for {billing_provider}. Which company appears on the receipt or statement?"
        )

    if not direct_available:
        result["verification_note"] = (
            f"I don't have a verified direct cancellation page for {name}; I won't guess a URL or service-specific steps. "
            "Use the service's official account or help center, or tell me the billing provider so I can route you accurately."
        )
    return result


def generate_cancellation_email(service_name, reason=""):
    identity = identify_subscription(service_name)
    name = identity.get("service_name") or "the subscription"
    reason_text = str(reason or "").strip()
    reason_line = f"\n\nReason: {reason_text}" if reason_text else ""
    return {
        "subscription_name": name,
        "subject": f"Request to cancel {name} subscription",
        "body": (
            f"Hello,\n\nI would like to cancel my {name} subscription and stop future renewals."
            f"{reason_line}\n\nPlease confirm whether the cancellation has been completed and let me know the date my access ends.\n\n"
            "Regards,\n[Your name]"
        ),
        "sent": False,
    }


def get_refund_guidance(service_name, billing_provider="unknown"):
    identity = identify_subscription(service_name)
    provider = _provider_name(billing_provider)
    name = identity.get("service_name")
    if provider in PROVIDER_GUIDES:
        guide = PROVIDER_GUIDES[provider]
        return {
            "service_name": name,
            "billing_provider": guide["name"],
            "guidance": "Refund eligibility depends on the purchase, region, and provider decision; submitting a request does not guarantee approval.",
            "official_links": [{"label": f"{guide['name']} refund help", "url": guide["refund_url"]}],
            "clarification_question": None,
        }

    service_key = next(
        (key for key, guide in SERVICE_GUIDES.items() if guide["name"].casefold() == str(name).casefold()),
        None,
    )
    service_guide = SERVICE_GUIDES.get(service_key, {})
    links = []
    if service_guide.get("support_url"):
        links.append({"label": f"{name} official billing or refund help", "url": service_guide["support_url"]})
    return {
        "service_name": name,
        "billing_provider": billing_provider,
        "guidance": "Refund policies vary. Contact the company that appears on the receipt and request a review; no refund is guaranteed.",
        "official_links": links,
        "clarification_question": (
            None if provider == "direct" else
            "Who billed the payment: the service directly, Google Play, Apple, or another provider? Refund requests usually go to the billing provider."
        ),
    }


def get_charge_guidance(service_name, billing_provider="unknown"):
    identity = identify_subscription(service_name)
    provider = _provider_name(billing_provider)
    name = identity.get("service_name")
    if provider == "apple_app_store":
        return {
            "service_name": name,
            "guidance": "Review the purchase in your Apple account. If it is eligible, request a refund or report the charge through Apple's official purchase support.",
            "official_links": [{"label": "Apple purchase and refund support", "url": PROVIDER_GUIDES[provider]["refund_url"]}],
            "clarification_question": None,
        }
    if provider == "google_play":
        return {
            "service_name": name,
            "guidance": "Review Google Play subscriptions and purchase history. If the charge is unfamiliar, use Google Play's official refund/support process and contact your bank promptly if you suspect unauthorized use.",
            "official_links": [
                {"label": "Google Play subscription management", "url": PROVIDER_GUIDES[provider]["cancel_url"]},
                {"label": "Google Play refund policies", "url": PROVIDER_GUIDES[provider]["refund_url"]},
            ],
            "clarification_question": None,
        }
    if provider in ("unknown", "other"):
        return {
            "service_name": name,
            "guidance": "Check the exact merchant name on the receipt or bank statement before disputing it. If you do not recognize or authorize the charge, contact your bank or card issuer promptly.",
            "official_links": [],
            "clarification_question": "What merchant or billing provider appears on the charge? Please don't share full card or account numbers.",
        }

    service_key = next(
        (key for key, guide in SERVICE_GUIDES.items() if guide["name"].casefold() == str(name).casefold()),
        None,
    )
    service_guide = SERVICE_GUIDES.get(service_key, {})
    links = ([{"label": f"{name} official billing help", "url": service_guide["charge_url"]}]
             if service_guide.get("charge_url") else [])
    return {
        "service_name": name,
        "guidance": "Compare the merchant name and amount with your service billing history. Contact the merchant through its official account or support channel; contact your bank if you suspect an unauthorized charge.",
        "official_links": links,
        "clarification_question": None,
    }


def get_cancellation_status_guidance(service_name, billing_provider="unknown"):
    result = get_cancellation_instructions(service_name, billing_provider)
    result["status_note"] = (
        "I cannot access your account or verify cancellation status. Check the subscription page or confirmation email from the billing provider; "
        "I will not claim it is canceled without an authorized account integration."
    )
    result["instructions"] = []
    return result


def execute_subscription_tool(name, arguments):
    arguments = arguments or {}
    tools = {
        "identify_subscription": lambda: identify_subscription(arguments.get("service_name", "")),
        "get_cancellation_instructions": lambda: get_cancellation_instructions(
            arguments.get("service_name", ""), arguments.get("billing_provider", "unknown")
        ),
        "generate_cancellation_email": lambda: generate_cancellation_email(
            arguments.get("service_name", ""), arguments.get("reason", "")
        ),
        "get_refund_guidance": lambda: get_refund_guidance(
            arguments.get("service_name", ""), arguments.get("billing_provider", "unknown")
        ),
        "get_charge_guidance": lambda: get_charge_guidance(
            arguments.get("service_name", ""), arguments.get("billing_provider", "unknown")
        ),
        "get_cancellation_status_guidance": lambda: get_cancellation_status_guidance(
            arguments.get("service_name", ""), arguments.get("billing_provider", "unknown")
        ),
    }
    if name == "classify_subscription_request":
        allowed_intents = {
            "cancel_subscription", "stop_auto_renewal", "refund_request", "unexpected_charge",
            "billing_dispute", "cancellation_email", "cancellation_status", "subscription_question", "other",
        }
        intent = str(arguments.get("intent", "other")).strip().lower()
        return {
            "intent": intent if intent in allowed_intents else "other",
            "service_name": str(arguments.get("service_name", "")).strip() or None,
            "billing_provider": _provider_name(arguments.get("billing_provider", "unknown")),
            "confidence_note": str(arguments.get("confidence_note", ""))[:240],
        }
    if name not in tools:
        raise ValueError(f"Unsupported subscription tool: {name}")
    return tools[name]()


SUBSCRIPTION_TOOL_DECLARATIONS = [{
    "function_declarations": [
        {
            "name": "classify_subscription_request",
            "description": "Classify every new user message and extract the service and billing provider if stated. Never infer provider from service name alone.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "intent": {"type": "STRING", "enum": [
                        "cancel_subscription", "stop_auto_renewal", "refund_request", "unexpected_charge",
                        "billing_dispute", "cancellation_email", "cancellation_status", "subscription_question", "other",
                    ]},
                    "service_name": {"type": "STRING"},
                    "billing_provider": {"type": "STRING", "enum": ["direct", "google_play", "apple_app_store", "other", "unknown"]},
                    "confidence_note": {"type": "STRING"},
                },
                "required": ["intent", "billing_provider"],
            },
        },
        {
            "name": "identify_subscription",
            "description": "Resolve a service name, alias, or likely spelling mistake. Preserve arbitrary new service names instead of rejecting them.",
            "parameters": {"type": "OBJECT", "properties": {"service_name": {"type": "STRING"}}, "required": ["service_name"]},
        },
        {
            "name": "get_cancellation_instructions",
            "description": "Return cancellation steps only when backed by the local verified official-source catalog or provider guide. Ask when billing provider is uncertain.",
            "parameters": {"type": "OBJECT", "properties": {
                "service_name": {"type": "STRING"},
                "billing_provider": {"type": "STRING", "enum": ["direct", "google_play", "apple_app_store", "other", "unknown"]},
            }, "required": ["service_name", "billing_provider"]},
        },
        {
            "name": "generate_cancellation_email",
            "description": "Create a copyable, personalized cancellation email draft. It must not be sent and must not claim to be sent.",
            "parameters": {"type": "OBJECT", "properties": {
                "service_name": {"type": "STRING"}, "reason": {"type": "STRING"},
            }, "required": ["service_name"]},
        },
        {
            "name": "get_refund_guidance",
            "description": "Give cautious refund guidance and official provider links without guaranteeing eligibility or approval.",
            "parameters": {"type": "OBJECT", "properties": {
                "service_name": {"type": "STRING"},
                "billing_provider": {"type": "STRING", "enum": ["direct", "google_play", "apple_app_store", "other", "unknown"]},
            }, "required": ["service_name", "billing_provider"]},
        },
        {
            "name": "get_charge_guidance",
            "description": "Help with an unexpected subscription charge or billing dispute using verified provider sources and safe steps.",
            "parameters": {"type": "OBJECT", "properties": {
                "service_name": {"type": "STRING"},
                "billing_provider": {"type": "STRING", "enum": ["direct", "google_play", "apple_app_store", "other", "unknown"]},
            }, "required": ["service_name", "billing_provider"]},
        },
        {
            "name": "get_cancellation_status_guidance",
            "description": "Explain how the user can check cancellation status; this tool cannot access accounts or confirm a cancellation.",
            "parameters": {"type": "OBJECT", "properties": {
                "service_name": {"type": "STRING"},
                "billing_provider": {"type": "STRING", "enum": ["direct", "google_play", "apple_app_store", "other", "unknown"]},
            }, "required": ["service_name", "billing_provider"]},
        },
    ]
}]