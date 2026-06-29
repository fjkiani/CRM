import frappe

def run():
    """
    Deletes ALL leads from the system efficiently.
    """
    frappe.flags.in_test = True # Squelch some notifications
    
    # Get all lead names
    leads = frappe.db.get_all("CRM Lead", pluck="name")
    total = len(leads)
    
    if total == 0:
        print("No leads found to delete.")
        return

    print(f"Prophet Warning: Deleting {total} CRM Leads...")
    
    # Check if we can use bulk delete (lighter) or need loop
    # Looping is safer for linked docs cleanup
    for i, lead in enumerate(leads):
        try:
            frappe.delete_doc("CRM Lead", lead, force=1, ignore_permissions=True)
            if (i+1) % 100 == 0:
                print(f"Deleted {i+1}/{total}...")
                frappe.db.commit() # Commit periodically
        except Exception as e:
            print(f"Error deleting {lead}: {e}")

    frappe.db.commit()
    print(f"✅ Mission Complete: Deleted {total} leads.")
