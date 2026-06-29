import frappe

@frappe.whitelist()
def get_dossier(phone=None, email=None):
    """
    Retrieves intelligence dossier for a given phone or email.
    Priority: Lead Prospect > Contact > Lead
    """
    
    # 1. Check Lead Prospect (Iron SDR Target)
    if email:
        prospect = frappe.db.get_value("Lead Prospect", {"pi_email": email}, "*", as_dict=True)
        if prospect:
            prospect["doctype"] = "Lead Prospect"
            return {"message": prospect}
            
    # 2. Check Standard Contact
    if phone:
        contact = frappe.db.get_value("Contact", {"mobile_no": phone}, "*", as_dict=True)
        if contact:
            contact["doctype"] = "Contact"
            return {"message": contact}
            
    return {"message": None}
