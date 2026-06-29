import frappe
from frappe.utils import random_string
from crm.crm.leadgen.autodialer import process_campaign

def run():
    print("🚀 Starting Auto-Dialer Verification...")
    
    # 1. Create a Test Lead
    lead_name = "test-lead-" + random_string(5)
    lead = frappe.get_doc({
        "doctype": "Lead Prospect",
        "first_name": "TestTarget",
        "last_name": "Verification",
        "company_name": "Zeta Corp",
        "title": "CTO",
        "mobile_no": "+15550199", # Dummy number
        "status": "New"
    })
    lead.insert(ignore_permissions=True)
    print(f"✅ Created Lead: {lead.name} ({lead.mobile_no})")
    
    # 2. Create a Test Campaign
    camp_name = "test-camp-" + random_string(5)
    campaign = frappe.get_doc({
        "doctype": "Vapi Campaign",
        "campaign_name": camp_name,
        "status": "Active",
        "vapi_assistant_id": "ephemeral",
        "phone_number_id": "dummy-phone-id",
        "target_list_filter": str({"name": lead.name}), # Target ONLY this lead
        "daily_budget": 100,
        "max_concurrent_calls": 5,
        "script_override": "This is a test call for verification."
    })
    campaign.insert(ignore_permissions=True)
    print(f"✅ Created Campaign: {campaign.name}")
    
    # 3. Executing Dialer
    print("📞 Executing Auto-Dialer...")
    try:
        process_campaign(campaign)
        print("✅ Execution completed without crash.")
    except Exception as e:
        print(f"❌ Execution crashed: {e}")
        
    # 4. Verify Log Creation
    logs = frappe.get_all("Vapi Call Log", filters={"lead": lead.name}, fields=["name", "status", "vapi_call_id"])
    if logs:
        print(f"✅ Success! Vapi Call Log created: {logs[0].name} (Status: {logs[0].status}, Call ID: {logs[0].vapi_call_id})")
    else:
        print("❌ Failed! No Vapi Call Log found.")
        
    # Cleanup
    # frappe.delete_doc("Vapi Campaign", campaign.name)
    # frappe.delete_doc("Lead Prospect", lead.name)
    print("🏁 Verification Finished.")

if __name__ == "__main__":
    frappe.connect()
    run()
