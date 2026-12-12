frappe.ui.form.on("Engineering Review", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.requires_supplier_quotation) {
			frm.add_custom_button(__("Request for Quotation"), () =>
				frappe.model.open_mapped_doc({
					method: "business_control_center.business_control_center.doctype.engineering_review.engineering_review.make_request_for_quotation",
					frm,
				}), __("Create"));
		}
		if (!frm.is_new() && frm.doc.opportunity) {
			frm.add_custom_button(__("Quotation"), () =>
				frappe.model.open_mapped_doc({
					method: "erpnext.crm.doctype.opportunity.opportunity.make_quotation",
					source_name: frm.doc.opportunity,
				}), __("Create"));
		}
	},
});
