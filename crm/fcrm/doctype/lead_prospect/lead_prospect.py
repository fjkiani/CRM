# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

class LeadProspect(Document):
	def validate(self):
		self.set_full_name()

	def set_full_name(self):
		# If we split names later, logic goes here.
		pass
