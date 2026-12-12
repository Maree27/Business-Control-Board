frappe.listview_settings["Process Tracker"] = {
	add_fields: ["status", "sla_status", "is_blocked"],
	get_indicator(doc) {
		if (doc.status !== "Open") {
			return [__(doc.status), doc.status === "Won" ? "green" : "gray", "status,=," + doc.status];
		}
		if (doc.is_blocked) return [__("Blocked"), "red", "is_blocked,=,1"];
		const map = { "On Track": "green", "Due Soon": "orange", Overdue: "red", "No SLA": "blue" };
		return [__(doc.sla_status), map[doc.sla_status] || "gray", "sla_status,=," + doc.sla_status];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Open Board"), () => frappe.set_route("process-board"));
	},
};
