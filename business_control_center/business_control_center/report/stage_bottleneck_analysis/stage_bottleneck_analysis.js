frappe.query_reports["Stage Bottleneck Analysis"] = {
	filters: [
		{ fieldname: "board", label: __("Board"), fieldtype: "Link", options: "Control Board", reqd: 1,
		  default: "Sales Process" },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "bottleneck" && data && data.bottleneck) {
			value = `<span class="indicator-pill red">${value}</span>`;
		}
		return value;
	},
};
