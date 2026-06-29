# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import now_datetime, add_days

def check_sequences():
    """
    Scheduled job (hourly).
    Finds active Sequence Instances with due steps and executes them.
    """
    now = now_datetime()
    instances = frappe.get_all("Outreach Sequence Instance", 
        filters={
            "status": "Active",
            "next_step_scheduled": ["<=", now],
            "response_received": 0  # Stop if responded
        },
        fields=["name", "sequence", "current_step", "prospect"]
    )
    
    for inst_data in instances:
        process_instance(inst_data['name'])

def process_instance(instance_name):
    """
    Advance a single instance to the next step.
    """
    instance = frappe.get_doc("Outreach Sequence Instance", instance_name)
    sequence = frappe.get_doc("Outreach Sequence", instance.sequence)
    
    # Get current step definition
    step = frappe.get_value("Outreach Step", 
        {"sequence": sequence.name, "step_order": instance.current_step},
        ["name", "template_type"], # channel is on Sequence generally, or Step override?
        as_dict=True
    )
    
    # Assuming Channel is defined on Sequence for now (Simpler)
    channel = sequence.channel
    
    if not step:
        # End of sequence
        instance.status = "Completed"
        instance.save()
        return

    # Execute Action
    try:
        execute_action(instance, step, channel)
        
        # Schedule next step
        next_step_order = instance.current_step + 1
        next_step = frappe.get_value("Outreach Step",
            {"sequence": sequence.name, "step_order": next_step_order},
            ["offset_days"],
            as_dict=True
        )
        
        if next_step:
            instance.current_step = next_step_order
            instance.next_step_scheduled = add_days(now_datetime(), next_step['offset_days'])
        else:
            instance.status = "Completed"
            instance.next_step_scheduled = None
            
        instance.last_step_executed = now_datetime()
        instance.save()
        
    except Exception as e:
        frappe.log_error(f"Sequence Execution Failed: {instance.name} - {str(e)}")

import sys
import os

# Add EAIA to path for skills import
eaia_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))), "assistant", "executive-ai-assistant-main")
if eaia_path not in sys.path:
    sys.path.append(eaia_path)

try:
    from eaia.skills.research_tool import ResearchIntelligence
except ImportError:
    ResearchIntelligence = None

def execute_action(instance, step, channel):
    """
    Performs the outreach (check channel, generate content, send).
    """
    prospect = frappe.get_doc("Lead Prospect", instance.prospect)
    
    # 1. Personalize Content (The "Brain")
    research_summary = "No research found."
    if ResearchIntelligence:
        # Check if we have cached research, if not fetch it
        # ( Ideally this should be cached in the Prospect DocType to avoid repeated calls)
        pubs = ResearchIntelligence.get_pi_publications(prospect.pi_name, limit=1)
        if pubs:
            paper = pubs[0]
            research_summary = f"your recent paper '{paper['title']}' ({paper['date']})"
    
    # 2. Generate Message (Template Injection)
    # Simple F-String simulator for now. In production, use Jinja2.
    if channel == "Email":
        subject = f"Question about {research_summary}"
        body = f"Hi Dr. {prospect.last_name},\n\nI was reading {research_summary} and found it fascinating.\n\nCould we discuss how KELIM validation fits into this?"
        
        # 3. "Send" (Log it)
        frappe.log_error(f"💌 [SENT EMAIL] To: {prospect.email}\nSubj: {subject}\nBody: {body}", "Outreach Automation")
        
    elif channel == "Call":
        frappe.log_error(f"📞 [QUEUED CALL] To: {prospect.full_name} ({prospect.phone})\nContext: {research_summary}", "Outreach Automation")
        # trigger_vapi_call(prospect, research_summary)
