import frappe
import requests
import json
import os
from frappe.utils import now_datetime, get_datetime

VAPI_URL = "https://api.vapi.ai/call"
# Hardcoded for now, ideally moved to Site Config or Settings
VAPI_API_KEY = os.getenv("VAPI_API_KEY", "53593b76-8c70-46e2-b01a-d2996afec5ba")

def run_autodialer():
    """
    Cron Entry Point.
    Scheduled to run every 10 minutes (or 1 minute in aggressive mode).
    """
    active_campaigns = frappe.get_all(
        "Vapi Campaign",
        filters={"status": "Active"},
        fields=["name", "daily_budget", "max_concurrent_calls", "target_list_filter", "script_override", "phone_number_id", "vapi_assistant_id"]
    )
    
    for campaign in active_campaigns:
        process_campaign(campaign)

def process_campaign(campaign):
    """
    Core Logic for a single campaign.
    """
    # 1. Check Constraints
    current_calls = frappe.db.count("Vapi Call Log", filters={
        "status": ["in", ["Queued", "Ringing", "In-Progress"]]
    })
    
    if current_calls >= campaign.max_concurrent_calls:
        frappe.logger().info(f"Skipping Campaign {campaign.name}: Max Concurrent Calls Reached ({current_calls}/{campaign.max_concurrent_calls})")
        return

    # TODO: Check Daily Budget (requires summing up 'cost' in logs for today)

    # 2. Fetch Leads
    # Interpret strings as dicts if needed
    filters = campaign.target_list_filter
    if isinstance(filters, str):
        try:
            filters = json.loads(filters)
        except:
            filters = {} # Safety fallback
    
    # Exclude already called leads for this campaign (deduplication)
    # This matches leads that have ANY log linked to them? 
    # For now, let's keep it simple: Leads in 'New' status that haven't been called today.
    
    # We need to find leads that match filters and DO NOT have a Vapi Call Log for this campaign
    # This is expensive to query directly, so we'll fetch a batch and filter in python for MVP.
    candidates = frappe.get_list("Lead Prospect", filters=filters, limit=50, fields=["name", "mobile_no", "first_name", "title", "company_name"])
    
    for lead in candidates:
        if current_calls >= campaign.max_concurrent_calls:
            break
            
        # Check if already called recently (e.g. last 24h)
        last_call = frappe.db.exists("Vapi Call Log", {
            "lead": lead.name,
            "creation": [">", str(get_datetime().date())]
        })
        
        if last_call:
            continue
            
        # Dispatch Call
        dispatch_call(campaign, lead)
        current_calls += 1

def dispatch_call(campaign, lead):
    """
    Fire the Vapi API request.
    """
    phone_number = lead.mobile_no
    if not phone_number:
        return

    # Prepare System Message
    prompt = campaign.script_override or f"You are calling {lead.first_name} from {lead.company_name}. Your goal is to schedule a meeting."
    
    payload = {
        "phoneNumberId": campaign.phone_number_id,
        "customer": {
            "number": phone_number,
            "name": lead.first_name
        },
        "assistant": {
            "firstMessage": f"Hello {lead.first_name}, this is Nyx calling.",
            "model": {
                "provider": "openai",
                "model": "gpt-3.5-turbo",
                "messages": [
                    {
                        "role": "system",
                        "content": prompt
                    }
                ]
            },
            # Use 'assistantId' if provided to override ephemeral config
            # "assistantId": campaign.vapi_assistant_id 
        }
    }
    
    # If a generic assistant ID is used, use that instead of ephemeral
    if campaign.vapi_assistant_id and campaign.vapi_assistant_id != "ephemeral":
        payload["assistant"] = {
            "assistantId": campaign.vapi_assistant_id
        }

    headers = {
        "Authorization": f"Bearer {VAPI_API_KEY}",
        "Content-Type": "application/json"
    }

    try:
        response = requests.post(VAPI_URL, headers=headers, json=payload, timeout=10)
        res_data = response.json()
        
        status = "Queued" if response.status_code == 201 else "Failed"
        call_id = res_data.get("id")
        
        # Log to CRM
        log = frappe.get_doc({
            "doctype": "Vapi Call Log",
            "status": status,
            "lead": lead.name,
            "phone_number": phone_number,
            "vapi_call_id": call_id,
            "sams_analysis": f"Campaign: {campaign.name}"
        })
        log.insert(ignore_permissions=True)
        frappe.db.commit()
        
    except Exception as e:
        frappe.log_error(f"Vapi Call Error: {str(e)}")
