frappe.ui.form.on("Site Survey", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.status === "Completed") {
			frm.add_custom_button(__("Engineering Review"), () =>
				frappe.model.open_mapped_doc({
					method: "business_control_center.business_control_center.doctype.site_survey.site_survey.make_engineering_review",
					frm,
				}), __("Create"));
		}
	},
	site_address(frm) {
		if (!frm.doc.site_address) return frm.set_value("address_display", "");
		frappe.call({ method: "frappe.contacts.doctype.address.address.get_address_display",
			args: { address_dict: frm.doc.site_address } }).then((r) => frm.set_value("address_display", r.message));
	},
});
