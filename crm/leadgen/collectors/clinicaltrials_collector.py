# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import now_datetime
try:
    from pytrials.client import ClinicalTrials
except ImportError:
    ClinicalTrials = None

def run(job_name, params):
    """
    Execute the ClinicalTrials.gov collection job.
    Args:
        job_name (str): Name of the LeadGen Job document.
        params (dict): Search parameters (search_term, max_results, etc).
    """
    job = frappe.get_doc("LeadGen Job", job_name)
    job.status = "In Progress"
    job.save()

    try:
        if not ClinicalTrials:
            raise ImportError("pytrials library is not installed. Please install it in the bench environment.")

        ct = ClinicalTrials()
        search_term = params.get("search_term")
        max_results = int(params.get("max_results", 10))

        frappe.publish_realtime("leadgen_progress", {"progress": 10, "message": f"Searching for '{search_term}'..."})

        # Fetch fields
        fields = ["NCT Number", "Study Title", "Conditions", "Sponsor/Collaborators", "Locations"]
        results = ct.get_study_fields(
            search_expr=search_term,
            fields=fields,
            max_studies=max_results
        )

        # First row is headers
        if not results or len(results) <= 1:
            job.results_summary = "No results found."
            job.status = "Completed"
            job.save()
            return

        headers = results[0]
        data_rows = results[1:]
        
        count = 0
        for row in data_rows:
            row_dict = dict(zip(headers, row))
            nct_id = row_dict.get("NCT Number")
            
            # Check if Lead Prospect exists
            if not frappe.db.exists("Lead Prospect", {"nct_id": nct_id}):
                prospect = frappe.new_doc("Lead Prospect")
                prospect.company_name = row_dict.get("Sponsor/Collaborators", "Unknown")
                prospect.nct_id = nct_id
                prospect.lead_source = "ClinicalTrials.gov"
                # Parse contact info from Locations if available (complex, simplistic here)
                prospect.full_name = "Principal Investigator" # Placeholder
                prospect.title = row_dict.get("Study Title")
                prospect.save(ignore_permissions=True)
                count += 1
        
        job.results_summary = f"Successfully imported {count} new prospects."
        job.status = "Completed"
        job.save()
        frappe.publish_realtime("leadgen_progress", {"progress": 100, "message": "Job Complete."})

    except Exception as e:
        frappe.log_error(f"LeadGen Job Failed: {str(e)}")
        job.status = "Failed"
        job.error_log = str(e)
        job.save()
