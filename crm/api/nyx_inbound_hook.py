"""
Nyx Inbound Email Hook — Frappe → EAIA Reply Agent Bridge
==========================================================
Fires on Communication after_insert. If the email is inbound and
addressed to a known Nyx sender, forwards it to EAIA for LLM classification.

Registered in hooks.py:
    "Communication": {
        "after_insert": ["crm.api.nyx_inbound_hook.on_reply_received"],
    }
"""

import frappe
import json
import logging
import requests

logger = logging.getLogger(__name__)

# Known sender addresses that Nyx sends FROM
# If a reply comes TO one of these, it's a reply to our outreach
NYX_SENDER_ADDRESSES = None  # Loaded on first call


def _get_nyx_senders():
    """Lazy-load sender addresses from CRM Settings or env."""
    global NYX_SENDER_ADDRESSES
    if NYX_SENDER_ADDRESSES is not None:
        return NYX_SENDER_ADDRESSES

    # Try CRM Settings first, fallback to env
    try:
        settings = frappe.get_single("FCRM Settings")
        from_email = getattr(settings, "nyx_from_email", "") or ""
        if from_email:
            NYX_SENDER_ADDRESSES = set(e.strip().lower() for e in from_email.split(","))
            return NYX_SENDER_ADDRESSES
    except Exception:
        pass

    # Fallback: env vars
    import os
    from_email = os.getenv("GMAIL_USER", "") or os.getenv("FROM_EMAIL", "")
    NYX_SENDER_ADDRESSES = set(e.strip().lower() for e in from_email.split(",") if e.strip())

    return NYX_SENDER_ADDRESSES


def _get_eaia_base_url():
    """Get EAIA backend URL from settings or env."""
    try:
        settings = frappe.get_single("FCRM Settings")
        url = getattr(settings, "nyx_eaia_url", "") or ""
        if url:
            return url.rstrip("/")
    except Exception:
        pass

    import os
    return os.getenv("EAIA_BASE_URL", "http://localhost:8000").rstrip("/")


def on_reply_received(doc, method=None):
    """Frappe hook: fires after a Communication is inserted.

    Checks if this is an inbound email reply to a Nyx outbound,
    and if so, forwards it to EAIA for LLM classification + routing.

    This runs async via frappe.enqueue to avoid blocking the UI.
    """
    # Only process inbound emails
    if doc.communication_type != "Communication":
        return
    if doc.sent_or_received != "Received":
        return
    if doc.communication_medium != "Email":
        return

    # Check if this is a reply to one of our Nyx senders
    recipients = (doc.recipients or "").lower()
    senders = _get_nyx_senders()

    if not senders:
        return  # No Nyx senders configured, skip

    is_to_nyx = any(sender in recipients for sender in senders)
    if not is_to_nyx:
        return

    # Forward to EAIA asynchronously
    frappe.enqueue(
        _forward_to_eaia,
        queue="short",
        timeout=60,
        from_email=doc.sender or "",
        to_email=recipients,
        subject=doc.subject or "",
        body=doc.content or "",
        communication_name=doc.name,
        reference_doctype=doc.reference_doctype or "",
        reference_name=doc.reference_name or "",
    )

    logger.info(f"📨 Nyx: Forwarding reply from {doc.sender} to EAIA for classification")


def _forward_to_eaia(
    from_email, to_email, subject, body,
    communication_name="", reference_doctype="", reference_name=""
):
    """POST reply to EAIA /inbound/process-reply endpoint."""
    base_url = _get_eaia_base_url()
    url = f"{base_url}/inbound/process-reply"

    payload = {
        "from_email": from_email,
        "to_email": to_email,
        "subject": subject,
        "body": body,
        "raw_headers": {
            "frappe_communication": communication_name,
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
        },
    }

    try:
        resp = requests.post(url, json=payload, timeout=30)

        if resp.status_code == 200:
            result = resp.json()
            classification = result.get("classification", "UNKNOWN")
            logger.info(
                f"✅ Nyx reply classified: {from_email} → {classification} "
                f"(confidence: {result.get('confidence', 0):.0%})"
            )

            # Log the classification result back to the Communication
            frappe.db.set_value("Communication", communication_name, {
                "nyx_classification": classification,
                "nyx_confidence": result.get("confidence", 0),
            }, update_modified=False)
            frappe.db.commit()

        else:
            logger.error(f"EAIA reply processing failed: {resp.status_code} {resp.text[:200]}")

    except requests.exceptions.ConnectionError:
        logger.warning(f"EAIA not reachable at {url} — reply from {from_email} not processed")
    except Exception as e:
        logger.error(f"Nyx inbound hook error: {e}")
