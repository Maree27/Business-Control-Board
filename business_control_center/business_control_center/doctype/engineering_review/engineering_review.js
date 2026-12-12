// Engineering Review = the bill of materials. Rates come from the price list, then one click makes the Quotation.
const BCC_ER = "business_control_center.business_control_center.doctype.engineering_review.engineering_review";

frappe.ui.form.on("Engineering Review", {
	setup(frm) {
		frm.set_query("price_list", () => ({ filters: { selling: 1, enabled: 1 } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Quotation"), () =>
			frappe.model.open_mapped_doc({ method: `${BCC_ER}.make_quotation`, frm }), __("Create"));
		if (frm.doc.requires_supplier_quotation) {
			frm.add_custom_button(__("Request for Quotation"), () =>
				frappe.model.open_mapped_doc({ method: `${BCC_ER}.make_request_for_quotation`, frm }), __("Create"));
		}
	},
});

frappe.ui.form.on("Engineering Review Item", {
	qty: (frm, cdt, cdn) => bcc_er_amount(frm, cdt, cdn),
	rate: (frm, cdt, cdn) => bcc_er_amount(frm, cdt, cdn),
});

function bcc_er_amount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
	frm.set_value("total_amount", (frm.doc.items || []).reduce((t, r) => t + flt(r.amount), 0));
}
