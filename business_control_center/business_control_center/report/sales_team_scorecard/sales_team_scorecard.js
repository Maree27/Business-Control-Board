frappe.query_reports["Sales Team Scorecard"] = {
	filters: [
		{ fieldname: "board", label: __("Board"), fieldtype: "Link", options: "Control Board", default: "Sales Process" },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -30) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "score") {
			const color = data.score >= 80 ? "green" : data.score >= 60 ? "orange" : "red";
			value = `<span class="indicator-pill ${color}">${value}</span>`;
		}
		if (["missed_follow_ups", "no_next_step", "overdue"].includes(column.fieldname) && data[column.fieldname] > 0) {
			value = `<span class="text-danger bold">${value}</span>`;
		}
		return value;
	},
};
