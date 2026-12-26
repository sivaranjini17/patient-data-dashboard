(function () {
	"use strict";

	const root = document.documentElement;
	const themeButton = document.getElementById("theme-toggle");
	const themeLabel = themeButton && themeButton.querySelector(".theme-toggle-label");
	const sidebar = document.querySelector(".sidebar");
	const sidebarToggle = document.getElementById("sidebar-toggle");
	let activeTheme = "light";
	let chartDefinitions = {};
	let sidebarCollapsed = false;

	try {
		const savedTheme = window.localStorage.getItem("hospital-dashboard-theme");
		if (savedTheme === "light" || savedTheme === "dark") activeTheme = savedTheme;
	} catch (error) {
		// Theme switching still works when browser storage is unavailable.
	}

	try {
		sidebarCollapsed = window.localStorage.getItem("hospital-dashboard-sidebar-collapsed") === "true";
	} catch (error) {
		// The sidebar remains usable when browser storage is unavailable.
	}

	function setSidebarCollapsed(collapsed, persist) {
		if (!sidebar || !sidebarToggle) return;
		sidebarCollapsed = Boolean(collapsed);
		sidebar.classList.toggle("is-collapsed", sidebarCollapsed);
		const label = sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar";
		sidebarToggle.setAttribute("aria-expanded", String(!sidebarCollapsed));
		sidebarToggle.setAttribute("aria-label", label);
		sidebarToggle.title = label;
		if (persist) {
			try {
				window.localStorage.setItem("hospital-dashboard-sidebar-collapsed", String(sidebarCollapsed));
			} catch (error) {
				// Keep the selected state for this page when browser storage is unavailable.
			}
		}
	}

	setSidebarCollapsed(sidebarCollapsed, false);
	if (sidebarToggle) {
		sidebarToggle.addEventListener("click", function () {
			setSidebarCollapsed(!sidebarCollapsed, true);
		});
	}

	function chartTheme(theme) {
		const dark = theme === "dark";
		return {
			paper_bgcolor: dark ? "rgba(48,41,71,.52)" : "rgba(0,0,0,0)",
			plot_bgcolor: dark ? "rgba(48,41,71,.16)" : "rgba(0,0,0,0)",
			"font.color": dark ? "#F7F2FF" : "#373347",
			"title.font.color": dark ? "#F7F2FF" : "#373347",
			"title.font.size": dark ? 15 : 14,
			"legend.font.color": dark ? "#DED5F0" : "#77738A",
			"legend.font.size": dark ? 11 : 10,
			"legend.bgcolor": dark ? "rgba(25,22,41,.34)" : "rgba(0,0,0,0)",
			"legend.bordercolor": dark ? "rgba(81,70,101,.72)" : "rgba(0,0,0,0)",
			"legend.borderwidth": dark ? 1 : 0,
			"xaxis.color": dark ? "#C7BEDB" : "#77738A",
			"xaxis.linecolor": dark ? "#514665" : "#EAE5F1",
			"xaxis.gridcolor": dark ? "#514665" : "#EAE5F1",
			"xaxis.title.font.color": dark ? "#C7BEDB" : "#77738A",
			"xaxis.tickfont.color": dark ? "#C7BEDB" : "#77738A",
			"yaxis.color": dark ? "#C7BEDB" : "#77738A",
			"yaxis.linecolor": dark ? "#514665" : "#EAE5F1",
			"yaxis.gridcolor": dark ? "#514665" : "#EAE5F1",
			"yaxis.title.font.color": dark ? "#C7BEDB" : "#77738A",
			"yaxis.tickfont.color": dark ? "#C7BEDB" : "#77738A",
			"hoverlabel.bgcolor": dark ? "#191629" : "#FFFFFF",
			"hoverlabel.bordercolor": dark ? "#514665" : "#EAE5F1",
			"hoverlabel.font.color": dark ? "#F7F2FF" : "#373347",
			"hoverlabel.font.size": dark ? 12 : 11,
			"hoverlabel.align": "left",
			colorway: dark
				? ["#A78BFA", "#67C7F5", "#FF8FB1", "#6EE7B7", "#FFD18B", "#F0A6FF"]
				: ["#A995D8", "#D9EAF7", "#F8DFE5", "#DDF1E5", "#FFF0D9", "#E5E7F9"]
		};
	}

	function contrastChartColor(color, theme) {
		if (typeof color !== "string") return color;
		const lightPalette = {
			"#071a35": "#A995D8",
			"#e5b323": "#C98DA1",
			"#102b50": "#87B5D2",
			"#f5d36a": "#C99C67",
			"#dce4ef": "#84B79B",
			"#b98b18": "#C99C67",
			"#8a9bb3": "#9A9FCE",
			"#68778d": "#77738A"
		};
		const darkPalette = {
			"#071a35": "#A78BFA",
			"#e5b323": "#FF8FB1",
			"#102b50": "#67C7F5",
			"#f5d36a": "#FFD18B",
			"#dce4ef": "#6EE7B7",
			"#b98b18": "#F0A6FF",
			"#8a9bb3": "#C4A7FF",
			"#68778d": "#C7BEDB"
		};
		const palette = theme === "dark" ? darkPalette : lightPalette;
		return palette[color.toLowerCase()] || color;
	}

	function applyChartTraceTheme(element, definition, theme, render) {
		const figure = JSON.parse(definition);
		figure.data.forEach(function (trace, index) {
			const updates = {};
			if (trace.line && typeof trace.line.color === "string") {
				const color = contrastChartColor(trace.line.color, theme);
				updates["line.color"] = color;
			}
			if (trace.marker && typeof trace.marker.color === "string") {
				const color = contrastChartColor(trace.marker.color, theme);
				updates["marker.color"] = color;
			}
			if (trace.type === "scatter" && String(trace.mode || "").indexOf("markers") !== -1) {
				const lineColor = contrastChartColor(trace.line && trace.line.color, theme);
				const lineWidth = theme === "dark" ? 3.1 : (trace.line && trace.line.width) || 2.5;
				const markerSize = theme === "dark" ? 7 : 6;
				if (render) {
					trace.line = Object.assign({}, trace.line, { color: lineColor, width: lineWidth });
					trace.marker = Object.assign({}, trace.marker, {
						color: lineColor,
						size: markerSize
					});
					if (theme === "dark") {
						trace.marker.line = { color: "#302947", width: 1.5 };
					}
				} else {
					updates["line.width"] = lineWidth;
					updates["marker.color"] = lineColor;
					updates["marker.size"] = markerSize;
					updates["marker.line.color"] = theme === "dark" ? "#302947" : "rgba(0,0,0,0)";
					updates["marker.line.width"] = theme === "dark" ? 1.5 : 0;
				}
			}
			if (trace.type === "bar" && render) {
				trace.marker = Object.assign({}, trace.marker, { cornerradius: 5 });
			}
			if (trace.type === "pie") {
				if (!trace.marker) trace.marker = {};
				const piePalette = theme === "dark"
					? ["#A78BFA", "#67C7F5", "#FF8FB1", "#6EE7B7", "#FFD18B", "#F0A6FF"]
					: ["#A995D8", "#D9EAF7", "#F8DFE5", "#DDF1E5", "#FFF0D9", "#E5E7F9"];
				trace.marker.colors = (trace.labels || piePalette).map(function (_, colorIndex) {
					return piePalette[colorIndex % piePalette.length];
				});
				trace.marker.line = {
					color: theme === "dark" ? "#514665" : "#FFFFFF",
					width: 1.5
				};
				updates["marker.colors"] = [trace.marker.colors];
				updates["marker.line.color"] = trace.marker.line.color;
				updates["marker.line.width"] = trace.marker.line.width;
			}
			if (!render && Object.keys(updates).length) {
				Plotly.restyle(element, updates, [index]);
			}
		});
		return figure;
	}

	function applyChartTheme(theme) {
		if (typeof Plotly === "undefined") return;
		const layout = chartTheme(theme);
		document.querySelectorAll(".chart-panel.js-plotly-plot").forEach(function (element) {
			Plotly.relayout(element, layout);
			const definition = chartDefinitions[element.dataset.chart];
			if (definition) applyChartTraceTheme(element, definition, theme, false);
		});
	}

	function applyThemeToLayout(layout, theme) {
		const properties = chartTheme(theme);
		Object.keys(properties).forEach(function (path) {
			const parts = path.split(".");
			let target = layout;
			parts.slice(0, -1).forEach(function (part) {
				if (!target[part] || typeof target[part] !== "object") target[part] = {};
				target = target[part];
			});
			target[parts[parts.length - 1]] = properties[path];
		});
	}

	function setTheme(theme, persist) {
		activeTheme = theme === "dark" ? "dark" : "light";
		root.dataset.theme = activeTheme;
		if (themeButton) {
			const nextTheme = activeTheme === "dark" ? "light" : "dark";
			themeButton.setAttribute("aria-label", "Switch to " + nextTheme + " mode");
			themeButton.setAttribute("aria-pressed", String(activeTheme === "dark"));
			if (themeLabel) themeLabel.textContent = activeTheme === "dark" ? "Dark mode" : "Light mode";
		}
		if (persist) {
			try {
				window.localStorage.setItem("hospital-dashboard-theme", activeTheme);
			} catch (error) {
				// Keep the current theme for this page when browser storage is unavailable.
			}
		}
		applyChartTheme(activeTheme);
	}

	setTheme(activeTheme, false);
	if (themeButton) {
		themeButton.addEventListener("click", function () {
			setTheme(activeTheme === "dark" ? "light" : "dark", true);
		});
	}

	const chartData = document.getElementById("chart-data");
	if (chartData && typeof Plotly !== "undefined") {
		chartDefinitions = JSON.parse(chartData.textContent || "{}");
		const chartHeights = {
			"gender": 260,
			"outcome": 260,
			"readmission": 260,
			"condition-distribution": 330,
			"cost-by-age": 250,
			"stay-by-age": 250,
			"satisfaction-by-age": 250,
			"top-conditions": 320,
			"cost-by-condition": 320,
			"stay-by-condition": 320,
			"readmissions-by-condition": 320,
			"age-count": 280,
			"gender-by-age": 300,
			"procedure-count": 360,
			"cost-by-procedure": 380,
			"outcome-by-condition": 380,
			"readmission-rate-by-condition": 360,
			"satisfaction-distribution": 280,
			"satisfaction-by-condition": 360,
			"satisfaction-by-procedure": 360
		};
		document.querySelectorAll("[data-chart]").forEach(function (element) {
			const chart = chartDefinitions[element.dataset.chart];
			if (!chart) return;

			const figure = applyChartTraceTheme(element, chart, activeTheme, true);
			figure.layout.height = chartHeights[element.dataset.chart] || 260;
			applyThemeToLayout(figure.layout, activeTheme);
			Plotly.react(element, figure.data, figure.layout, {
				responsive: true,
				displaylogo: false
			}).then(function () {
				applyChartTraceTheme(element, chart, activeTheme, false);
			});
		});
	}

	const table = document.getElementById("patient-records-table");
	if (!table) return;

	const headers = table.querySelectorAll("thead th[data-sortable]");
	const body = table.tBodies[0];
	if (!body) return;

	headers.forEach(function (header, columnIndex) {
		function sortTable() {
			const direction = header.getAttribute("aria-sort") === "ascending"
				? "descending"
				: "ascending";
			const rows = Array.from(body.rows);
			if (rows.length === 1 && rows[0].cells.length === 1) return;

			const values = rows.map(function (row, index) {
				return { row: row, index: index, text: row.cells[columnIndex].textContent.trim() };
			});
			const numericValues = values.map(function (item) {
				if (item.text === "—" || item.text === "") return null;
				const value = Number(item.text.replace(/,/g, ""));
				return Number.isFinite(value) ? value : null;
			});
			const numericSort = numericValues.every(function (value, index) {
				return value !== null || values[index].text === "—" || values[index].text === "";
			});
			const multiplier = direction === "ascending" ? 1 : -1;

			values.sort(function (left, right) {
				if (numericSort) {
					const leftValue = Number(left.text.replace(/,/g, ""));
					const rightValue = Number(right.text.replace(/,/g, ""));
					const leftMissing = left.text === "—" || left.text === "";
					const rightMissing = right.text === "—" || right.text === "";
					if (leftMissing !== rightMissing) return leftMissing ? 1 : -1;
					if (!leftMissing && leftValue !== rightValue) {
						return (leftValue - rightValue) * multiplier;
					}
				} else {
					const comparison = left.text.localeCompare(right.text, undefined, {
						numeric: true,
						sensitivity: "base"
					});
					if (comparison !== 0) return comparison * multiplier;
				}
				return left.index - right.index;
			});

			values.forEach(function (item) {
				body.appendChild(item.row);
			});
			headers.forEach(function (candidate) {
				candidate.setAttribute("aria-sort", "none");
			});
			header.setAttribute("aria-sort", direction);
		}

		header.addEventListener("click", sortTable);
		header.addEventListener("keydown", function (event) {
			if (event.key === "Enter" || event.key === " ") {
				event.preventDefault();
				sortTable();
			}
		});
	});
})();
