# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

class LeadGenJob(Document):
	def before_save(self):
		if not self.status:
			self.status = "Queued"

	def on_submit(self):
		"""Enqueue the job when submitted"""
		if self.status == "Queued":
			if self.job_type == "ClinicalTrials":
				frappe.enqueue(
					"crm.leadgen.collectors.clinicaltrials_collector.run",
					queue="long",
					job_name=self.name,
					params=frappe.parse_json(self.params) if isinstance(self.params, str) else self.params
				)
				frappe.msgprint("Clinical Trials collection job queued successfully.")
			elif self.job_type == "NIH Reporter":
				# Placeholder for NIH collector
				frappe.msgprint("NIH Reporter collector not yet implemented")
			elif self.job_type == "ASCO Abstracts":
				# Placeholder for ASCO collector
				frappe.msgprint("ASCO collector not yet implemented")
