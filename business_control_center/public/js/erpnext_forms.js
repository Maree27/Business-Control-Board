// Shows the tracked sales item (stage, deadline, responsible) on ERPNext forms.
// Loaded through doctype_js in hooks.py, no ERPNext file is changed.
(function () {
	const COLORS = { "On Track": "green", "Due Soon": "orange", Overdue: "red", "No SLA": "blue", Completed: "blue" };

	function show_tracker(frm) {
		if (frm.is_new()) return;
		frappe
			.xcall("business_control_center.api.get_tracker_for", { doctype: frm.doctype, name: frm.doc.name })
			.then((t) => {
				if (!t) {
					if (["Lead", "Opportunity", "Quotation"].includes(frm.doctype) && frappe.model.can_create("Process Tracker")) {
						frm.add_custom_button(__("Start Tracking"), () => start_tracking(frm), __("Process Board"));
					}
					return;
				}
				const due = t.stage_due_on ? frappe.datetime.str_to_user(t.stage_due_on) : __("no deadline");
				const blocked = t.is_blocked ? ` · <b class="text-danger">${__("Blocked")}: ${frappe.utils.escape_html(t.blocked_reason || "")}</b>` : "";
				const state = t.status === "Open"
					? `${__("Stage")}: &nbsp;<b>${__(t.current_stage)}</b> · ${__(t.sla_status)} · ${__("Due")}: ${due}`
					: `${__("Sales process")}: <b>${__(t.status)}</b> (${__(t.current_stage)})`;
				frm.dashboard.set_headline_alert(
					`<div class="row"><div class="col-xs-12">
						<span class="indicator ${COLORS[t.sla_status] || "blue"}">${state}
						${t.responsible_name ? " · " + __("Responsible") + ": " + frappe.utils.escape_html(t.responsible_name) : ""}${blocked}</span>
						<a class="pull-right" style="margin-right: 28px" href="/app/process-tracker/${t.name}">${__("Open tracked item")}</a>
					</div></div>`
				);
				frm.add_custom_button(__("Open On Board"), () => frappe.set_route("process-board", t.board), __("Process Board"));
				frm.add_custom_button(__("Tracked Item"), () => frappe.set_route("Form", "Process Tracker", t.name), __("Process Board"));
			});
	}

	function start_tracking(frm) {
		frappe.xcall("business_control_center.api.get_boards").then((boards) => {
			const go = (board) => frappe
				.xcall("business_control_center.api.start_tracking", { doctype: frm.doctype, name: frm.doc.name, board })
				.then(() => frm.reload_doc());
			if (boards.length === 1) return go(boards[0].name);
			frappe.prompt(
				{ fieldname: "board", fieldtype: "Select", label: __("Board"), reqd: 1, options: boards.map((b) => b.name) },
				(v) => go(v.board),
				__("Start Tracking")
			);
		});
	}

	["Lead", "Opportunity", "Quotation", "Supplier Quotation", "Request for Quotation", "Sales Order"].forEach((dt) => {
		frappe.ui.form.on(dt, { refresh: show_tracker });
	});
})();
