"""
Sequence Manager API — Frappe endpoints for outreach cadence
Manages multi-step email sequences tied to Lead Prospect records.

Cadence (Nyx Default):
  Day 1: Initial email (fired by pipeline send_email_node)
  Day 3: Bump (reference first email, same thread)
  Day 7: Value add (new angle / insight)
  Day 14: Breakup (last touch)
"""
import frappe
import json
import requests
import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timedelta


# ── SEQUENCE CADENCE TEMPLATES ────────────────────────────────────────────────
CADENCE_STEPS = [
    {
        "step": 1,
        "day_offset": 0,
        "name": "Initial Email",
        "type": "email",
        "template": "initial"   # written by pipeline — no template needed here
    },
    {
        "step": 2,
        "day_offset": 3,
        "name": "Bump",
        "type": "email",
        "template": "bump"
    },
    {
        "step": 3,
        "day_offset": 7,
        "name": "Value Add",
        "type": "email",
        "template": "value_add"
    },
    {
        "step": 4,
        "day_offset": 14,
        "name": "Breakup",
        "type": "email",
        "template": "breakup"
    }
]

STEP_TEMPLATES = {
    "bump": {
        "subject_prefix": "Re: ",
        "body": """{name}, wanted to resurface my note from a few days ago.

{blind_spot}

Worth a 10 min look?

— Nyx"""
    },
    "value_add": {
        "subject": "New data point on {company}",
        "body": """{name}, since my last note — one update that's relevant to {company}:

{recent_event}

{specific_number}

This is exactly the signal we quantify at Zeta. Open to seeing the math?

— Nyx"""
    },
    "breakup": {
        "subject": "Closing the loop",
        "body": """{name}, I'll make this quick.

I've reached out a few times about {company}'s exposure to {blind_spot}.

If the timing's not right, no worries — I'll close out this thread.

If you're the wrong person, who should I speak with?

— Nyx"""
    }
}


# ── FRAPPE API ENDPOINTS ──────────────────────────────────────────────────────

@frappe.whitelist()
def enroll_prospect(prospect_id: str, sequence_name: str = "Nyx Default") -> dict:
    """
    Enroll a Lead Prospect into an outreach sequence.
    Creates an Outreach Sequence Instance with scheduled steps.
    """
    try:
        prospect = frappe.get_doc("Lead Prospect", prospect_id)
    except Exception:
        return {"success": False, "error": f"Lead Prospect {prospect_id} not found"}

    # Check if already enrolled
    existing = frappe.get_all(
        "Outreach Sequence Instance",
        filters={"prospect": prospect_id, "status": "Active"},
        limit=1
    )
    if existing:
        return {"success": False, "error": "Already enrolled in active sequence", "instance": existing[0].name}

    now = datetime.utcnow()
    next_step_date = now + timedelta(days=CADENCE_STEPS[1]["day_offset"])

    instance = frappe.get_doc({
        "doctype": "Outreach Sequence Instance",
        "sequence": sequence_name,
        "prospect": prospect_id,
        "status": "Active",
        "start_date": now.strftime("%Y-%m-%d"),
        "current_step": 1,
        "total_steps": len(CADENCE_STEPS),
        "completed_steps": 1,  # Step 1 = initial email already sent by pipeline
        "next_step_scheduled": next_step_date.strftime("%Y-%m-%d %H:%M:%S"),
        "notes": json.dumps({"enrolled_by": "nyx_pipeline", "enrolled_at": now.isoformat()})
    })
    instance.insert(ignore_permissions=True)
    frappe.db.commit()

    return {
        "success": True,
        "instance_id": instance.name,
        "prospect_id": prospect_id,
        "next_step": "Bump",
        "next_step_date": next_step_date.strftime("%Y-%m-%d"),
        "total_steps": len(CADENCE_STEPS)
    }


@frappe.whitelist()
def get_due_steps() -> list:
    """Return all sequence instances where next_step_scheduled <= now and status=Active."""
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    instances = frappe.db.sql("""
        SELECT osi.name, osi.prospect, osi.current_step, osi.completed_steps,
               osi.next_step_scheduled, osi.notes,
               lp.pi_name, lp.pi_email, lp.institution,
               lp.notes as prospect_notes
        FROM `tabOutreach Sequence Instance` osi
        JOIN `tabLead Prospect` lp ON lp.name = osi.prospect
        WHERE osi.status = 'Active'
          AND osi.response_received = 0
          AND osi.unsubscribed = 0
          AND osi.next_step_scheduled <= %s
    """, now, as_dict=True)
    return instances


@frappe.whitelist()
def fire_due_steps() -> dict:
    """
    Scheduled task: fire all due outreach steps.
    Call from bench: bench --site crm.localhost execute crm.api.sequence_manager.fire_due_steps
    """
    due = get_due_steps()
    fired = []
    errors = []

    for inst in due:
        try:
            result = _fire_step(inst)
            fired.append(result)
        except Exception as e:
            errors.append({"instance": inst.get("name"), "error": str(e)})

    return {"fired": len(fired), "errors": len(errors), "details": fired, "error_details": errors}


def _fire_step(inst: dict) -> dict:
    """Fire the next step for a sequence instance."""
    step_num = (inst.get("completed_steps") or 1) + 1
    if step_num > len(CADENCE_STEPS):
        # Mark complete
        frappe.db.set_value("Outreach Sequence Instance", inst["name"], {
            "status": "Completed",
            "next_step_scheduled": None
        })
        frappe.db.commit()
        return {"instance": inst["name"], "action": "completed"}

    step = CADENCE_STEPS[step_num - 1]
    template = STEP_TEMPLATES.get(step["template"], {})

    # Extract context from prospect notes (pipeline stored full JSON)
    signals = {}
    try:
        prospect_notes = json.loads(inst.get("prospect_notes") or "{}")
        signals = prospect_notes.get("signals", {})
    except Exception:
        pass

    to_email = inst.get("pi_email", "")
    name_parts = (inst.get("pi_name") or "").split()
    first_name = name_parts[0] if name_parts else "there"
    company = inst.get("institution", "your firm")

    blind_spot = signals.get("blind_spot", "systematic macro-only models miss biological mechanism data")[:200]
    recent_event = signals.get("recent_event", "market developments relevant to your portfolio")
    specific_number = signals.get("specific_number", "")

    subject = template.get("subject", f"Re: {signals.get('subject', company + ' Intelligence')}").format(
        company=company
    )
    body = template.get("body", "").format(
        name=first_name, company=company, blind_spot=blind_spot,
        recent_event=recent_event, specific_number=specific_number
    )

    # Fire via SMTP
    email_result = _smtp_send(to_email, subject, body)

    # Advance sequence
    next_step_num = step_num + 1
    if next_step_num <= len(CADENCE_STEPS):
        next_offset = CADENCE_STEPS[next_step_num - 1]["day_offset"]
        start = datetime.strptime(inst.get("start_date", datetime.utcnow().strftime("%Y-%m-%d")), "%Y-%m-%d")
        next_dt = start + timedelta(days=next_offset)
        frappe.db.set_value("Outreach Sequence Instance", inst["name"], {
            "current_step": step_num,
            "completed_steps": step_num,
            "last_step_executed": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "next_step_scheduled": next_dt.strftime("%Y-%m-%d %H:%M:%S")
        })
    else:
        frappe.db.set_value("Outreach Sequence Instance", inst["name"], {
            "current_step": step_num,
            "completed_steps": step_num,
            "last_step_executed": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "Completed",
            "next_step_scheduled": None
        })

    frappe.db.commit()

    # ── Update Nyx custom fields on the CRM Lead ─────────────────────
    prospect_id = inst.get("prospect_id", "")
    if prospect_id:
        try:
            frappe.db.set_value("CRM Lead", prospect_id, {
                "nyx_sequence_step": step_num,
                "nyx_sequence_status": "Completed" if step_num >= len(CADENCE_STEPS) else "Active",
                "outreach_status": "Complete" if step_num >= len(CADENCE_STEPS) else "Sequencing",
            }, update_modified=False)
        except Exception:
            pass  # Non-fatal — custom fields may not exist yet

    return {
        "instance": inst["name"],
        "prospect": inst.get("pi_name"),
        "step": step["name"],
        "to": to_email,
        "sent": email_result.get("sent", False),
        "error": email_result.get("error", "")
    }


def _smtp_send(to_email: str, subject: str, body: str) -> dict:
    """Send via SMTP using env vars from Frappe site config or env."""
    smtp_user = os.getenv("GMAIL_USER", os.getenv("SMTP_USER", ""))
    smtp_pass = os.getenv("GMAIL_APP_PASSWORD", os.getenv("SMTP_PASS", ""))
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))

    if not (smtp_user and smtp_pass):
        return {"sent": False, "error": "No SMTP credentials (set GMAIL_USER + GMAIL_APP_PASSWORD)"}

    try:
        msg = MIMEMultipart()
        msg["From"] = smtp_user
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP(smtp_host, smtp_port) as s:
            s.starttls()
            s.login(smtp_user, smtp_pass)
            s.sendmail(smtp_user, [to_email], msg.as_string())
        return {"sent": True}
    except Exception as e:
        return {"sent": False, "error": str(e)}


@frappe.whitelist()
def get_pipeline_runs(limit: int = 50) -> list:
    """
    Return all Lead Prospects created by Nyx pipeline with full context.
    Used by the pipeline run dashboard.
    """
    prospects = frappe.db.sql("""
        SELECT 
            lp.name, lp.pi_name, lp.pi_email, lp.institution,
            lp.lead_score, lp.tier, lp.outreach_status,
            lp.creation, lp.modified,
            lp.notes,
            osi.status as sequence_status,
            osi.current_step, osi.total_steps, osi.completed_steps,
            osi.response_received, osi.meeting_scheduled,
            osi.next_step_scheduled
        FROM `tabLead Prospect` lp
        LEFT JOIN `tabOutreach Sequence Instance` osi ON osi.prospect = lp.name
        WHERE lp.source = 'Nyx Pipeline'
        ORDER BY lp.creation DESC
        LIMIT %s
    """, limit, as_dict=True)

    # Parse nested notes JSON
    for p in prospects:
        try:
            parsed = json.loads(p.get("notes") or "{}")
            p["framework"] = parsed.get("framework", "")
            p["email_subject"] = parsed.get("email_subject", "")
            p["blind_spot"] = (parsed.get("signals") or {}).get("blind_spot", "")[:120]
            p["review_result"] = parsed.get("review_result", "")
        except Exception:
            pass

    return prospects


@frappe.whitelist()
def mark_response(instance_id: str) -> dict:
    """Mark a sequence instance as having received a response — stops the sequence."""
    frappe.db.set_value("Outreach Sequence Instance", instance_id, {
        "response_received": 1,
        "response_date": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "Completed"
    })
    frappe.db.commit()
    return {"success": True, "instance_id": instance_id}


@frappe.whitelist()
def mark_unsubscribed(prospect_id: str) -> dict:
    """Immediately stop all active sequences for a prospect."""
    instances = frappe.get_all(
        "Outreach Sequence Instance",
        filters={"prospect": prospect_id, "status": "Active"},
        pluck="name"
    )
    for iname in instances:
        frappe.db.set_value("Outreach Sequence Instance", iname, {
            "unsubscribed": 1,
            "unsubscribe_date": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "Cancelled"
        })
    frappe.db.set_value("Lead Prospect", prospect_id, "outreach_status", "Unsubscribed")
    frappe.db.commit()
    return {"success": True, "stopped": len(instances)}
