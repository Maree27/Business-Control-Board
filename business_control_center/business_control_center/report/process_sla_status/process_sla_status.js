frappe.query_reports["Process SLA Status"] = {
	filters: [
		{ fieldname: "board", label: __("Board"), fieldtype: "Link", options: "Control Board" },
		{ fieldname: "current_stage", label: __("Stage"), fieldtype: "Data" },
		{ fieldname: "responsible", label: __("Responsible"), fieldtype: "Link", options: "User" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "sla_status", label: __("SLA"), fieldtype: "Select", options: "\nOn Track\nDue Soon\nOverdue\nNo SLA" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "\nOpen\nOn Hold\nWon\nLost\nCancelled" },
		{ fieldname: "blocked_only", label: __("Blocked Only"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "sla_status" && data) {
			const color = { "On Track": "green", "Due Soon": "orange", Overdue: "red" }[data.sla_status] || "gray";
			value = `<span class="indicator-pill ${color}">${value}</span>`;
		}
		return value;
	},
};
