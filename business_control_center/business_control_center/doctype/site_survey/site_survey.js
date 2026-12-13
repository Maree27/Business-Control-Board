// Technician-friendly survey: pick a template, answer the checklist, list devices, equipment and cable.
frappe.ui.form.on("Site Survey", {
	setup(frm) {
		frm.set_query("survey_template", () => ({ filters: { enabled: 1 } }));
	},
	onload(frm) {
		if (frm.is_new()) bcc_fill_survey(frm);
	},
	opportunity(frm) {
		if (frm.is_new()) bcc_fill_survey(frm);
	},
	refresh(frm) {
		if (frm.is_new() && !frm.doc.surveyor) frm.set_value("surveyor", frappe.session.user);
		if (frm.is_new() && !frm.doc.survey_date) frm.set_value("survey_date", frappe.datetime.get_today());
		if (!frm.is_new() && frm.doc.status === "Completed") {
			frm.add_custom_button(__("Engineering Review"), () =>
				frappe.model.open_mapped_doc({
					method: "business_control_center.business_control_center.doctype.site_survey.site_survey.make_engineering_review",
					frm,
				}), __("Create"));
		}
		if (!frm.is_new() && ["Scheduled", "In Progress"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Mark Completed"), () => {
				frm.set_value("status", "Completed");
				frm.save();
			}).addClass("btn-primary");
		}
	},
	survey_template(frm) {
		if (!frm.doc.survey_template) return;
		const fill = () => frappe
			.xcall("business_control_center.business_control_center.doctype.survey_template.survey_template.get_template_rows",
				{ template: frm.doc.survey_template })
			.then((r) => {
				frm.clear_table("questions");
				frm.clear_table("items");
				r.questions.forEach((q) => frm.add_child("questions", q));
				r.items.forEach((i) => frm.add_child("items", i));
				frm.refresh_fields(["questions", "items"]);
			});
		if ((frm.doc.items || []).length || (frm.doc.questions || []).length) {
			frappe.confirm(__("Replace the checklist and items with the template?"), fill);
		} else {
			fill();
		}
	},
	site_address(frm) {
		if (!frm.doc.site_address) return frm.set_value("address_display", "");
		frappe.call({ method: "frappe.contacts.doctype.address.address.get_address_display",
			args: { address_dict: frm.doc.site_address } }).then((r) => frm.set_value("address_display", r.message));
	},
});

// Fill a new survey from its Opportunity and template, so the technician sees it all before saving.
function bcc_fill_survey(frm) {
	if (!frm.doc.opportunity) return;
	frappe
		.xcall("business_control_center.business_control_center.doctype.site_survey.site_survey.get_survey_defaults",
			{ opportunity: frm.doc.opportunity })
		.then(async (values) => {
			const { survey_template, ...rest } = values || {};
			const missing = {};
			Object.entries(rest).forEach(([k, v]) => {
				if (!frm.doc[k]) missing[k] = v;
			});
			if (Object.keys(missing).length) await frm.set_value(missing);
			// Set the template last, on its own, so its checklist and items load.
			if (survey_template && !frm.doc.survey_template) await frm.set_value("survey_template", survey_template);
		});
}
