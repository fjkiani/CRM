# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

class OutreachSequence(Document):
	def validate(self):
		if not self.owner:
			self.owner = frappe.session.user
