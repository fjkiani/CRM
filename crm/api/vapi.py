import frappe
import json

@frappe.whitelist(allow_guest=True)
def handle_webhook():
    """
    Endpoint for Vapi.ai Webhooks.
    URL: /api/method/crm.crm.api.vapi.handle_webhook
    """
    if frappe.request.method != "POST":
        return
        
    data = frappe.request.get_json()
    if not data:
        return
        
    message_type = data.get("message", {}).get("type") or data.get("type")
    call_id = data.get("message", {}).get("call", {}).get("id") or data.get("call", {}).get("id")
    
    if not call_id:
        # Some event types might differ in structure
        return
        
    # Find Log
    log_name = frappe.db.get_value("Vapi Call Log", {"vapi_call_id": call_id}, "name")
    
    if not log_name:
        frappe.log_error(f"Vapi Webhook: No log found for {call_id}: {data}")
        return
        
    log = frappe.get_doc("Vapi Call Log", log_name)
    
    if message_type == "status-update":
        status = data.get("message", {}).get("status")
        if status == "ringing":
            log.status = "Ringing"
        elif status == "in-progress":
            log.status = "In-Progress"
        elif status == "ended":
            log.status = "Completed"
            
    elif message_type == "end-of-call-report":
        log.status = "Completed"
        
        # Extract details
        report = data.get("message", {})
        log.duration_seconds = report.get("durationSeconds", 0)
        log.cost = report.get("cost", 0)
        log.recording_url = report.get("recordingUrl")
        log.transcript = report.get("transcript")
        
        # Summary / Analysis
        analysis = report.get("analysis", {}).get("summary")
        if analysis:
            log.sams_analysis = analysis
            
        # Check structured data extraction (if configured in Vapi)
        structured = report.get("analysis", {}).get("structuredData", {})
        outcome = structured.get("outcome")  # e.g. "Appointment Set"
        
        # Update Lead Prospect outreach_status based on outcome
        if log.lead:
            try:
                # Find linked Lead Prospect via phone or lead link
                prospect_name = None
                if log.phone_number:
                    prospect_name = frappe.db.get_value(
                        "Lead Prospect",
                        {"phone": log.phone_number},
                        "name"
                    )
                
                if prospect_name:
                    status_map = {
                        "Appointment Set": "Meeting Scheduled",
                        "Meeting Booked": "Meeting Scheduled",
                        "Follow Up": "Email Sent",
                        "Not Interested": "Closed",
                        "Voicemail": "Email Sent",
                    }
                    
                    new_status = status_map.get(outcome)
                    
                    # Fallback: infer from transcript if no structured outcome
                    if not new_status and log.transcript:
                        transcript_lower = (log.transcript or "").lower()
                        if any(w in transcript_lower for w in ["schedule", "calendar", "book", "meeting"]):
                            new_status = "Meeting Scheduled"
                        elif any(w in transcript_lower for w in ["not interested", "remove", "stop"]):
                            new_status = "Closed"
                        elif log.duration_seconds and log.duration_seconds > 30:
                            new_status = "Replied"
                    
                    if new_status:
                        frappe.db.set_value("Lead Prospect", prospect_name, "outreach_status", new_status)
                        frappe.logger().info(f"📞 Vapi: Updated {prospect_name} → {new_status}")
            except Exception as e:
                frappe.log_error(f"Vapi Lead Update Error: {e}")

    log.save(ignore_permissions=True)
    frappe.db.commit()
    
    return {"status": "ok"}
