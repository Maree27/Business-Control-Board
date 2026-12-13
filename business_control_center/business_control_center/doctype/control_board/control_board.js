frappe.ui.form.on("Control Board", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("Open Board"), () => frappe.set_route("process-board", frm.doc.name));
		}
		frm.set_query("reference_doctype", "rules", () => ({ filters: { istable: 0, issingle: 0 } }));
	},
});
