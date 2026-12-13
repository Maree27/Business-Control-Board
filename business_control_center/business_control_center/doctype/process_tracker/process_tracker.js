// Copyright (c) 2026, Business Control Center Contributors
// For license information, please see license.txt

frappe.ui.form.on("Process Tracker", {
	refresh(frm) {
		if (frm.is_new()) return;
		const colors = { "On Track": "green", "Due Soon": "orange", Overdue: "red", "No SLA": "gray", Completed: "blue" };
		frm.page.set_indicator(__(frm.doc.status === "Open" ? frm.doc.sla_status : frm.doc.status),
			frm.doc.status === "Open" ? colors[frm.doc.sla_status] : frm.doc.status === "Won" ? "green" : "gray");

		frm.add_custom_button(__("Open Board"), () => frappe.set_route("process-board", frm.doc.board));
		if (!["Open", "On Hold"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Reopen"), () => bcc_tracker_call(frm, "close_tracker", { status: "Open" }));
			return;
		}

		frappe.db.get_doc("Control Board", frm.doc.board).then((board) => {
			const stages = board.stages.map((s) => s.stage_name);
			frm.add_custom_button(__("Move To Stage"), () => {
				frappe.prompt(
					[
						{ fieldname: "stage", fieldtype: "Select", label: __("Stage"), options: stages, default: frm.doc.current_stage, reqd: 1 },
						{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason (needed when moving back or skipping)") },
					],
					(v) => bcc_tracker_call(frm, "move_tracker", { stage: v.stage, reason: v.reason }),
					__("Move To Stage")
				);
			}, __("Actions"));
			const stage = board.stages.find((s) => s.stage_name === frm.doc.current_stage);
			if (stage && stage.action_hint) {
				frm.dashboard.set_headline(`<span class="text-muted">${__("Next step")}: ${frappe.utils.escape_html(stage.action_hint)}</span>`);
			}
		});

		if (frm.doc.is_blocked) {
			frm.add_custom_button(__("Unblock"), () => bcc_tracker_call(frm, "set_blocked", { blocked: 0 }), __("Actions"));
		} else {
			frm.add_custom_button(__("Block"), () => frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("What is blocking it?"), reqd: 1 },
				(v) => bcc_tracker_call(frm, "set_blocked", { blocked: 1, reason: v.reason }), __("Block")
			), __("Actions"));
		}
		frm.add_custom_button(frm.doc.status === "On Hold" ? __("Resume") : __("Put On Hold"),
			() => bcc_tracker_call(frm, "close_tracker", { status: frm.doc.status === "On Hold" ? "Open" : "On Hold" }), __("Actions"));
		frm.add_custom_button(__("Mark Lost"), () => frappe.prompt(
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
			(v) => bcc_tracker_call(frm, "close_tracker", { status: "Lost", reason: v.reason }), __("Mark Lost")
		), __("Actions"));
		frm.add_custom_button(__("Log Follow Up"), () => frappe.prompt(
			[
				{ fieldname: "outcome", fieldtype: "Select", label: __("Outcome"), reqd: 1, default: "Interested",
				  options: ["No Response", "Interested", "Needs Revision", "Negotiation", "Verbal Approval", "On Hold", "Lost"] },
				{ fieldname: "summary", fieldtype: "Small Text", label: __("Note (optional)") },
			],
			(v) => bcc_tracker_call(frm, "log_follow_up", v), __("Log Follow Up")
		));
	},
});

function bcc_tracker_call(frm, method, args) {
	return frappe.xcall(`business_control_center.api.${method}`, Object.assign({ name: frm.doc.name }, args))
		.then(() => frm.reload_doc());
}
