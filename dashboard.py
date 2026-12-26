from __future__ import annotations

import random
import re
import sqlite3
from io import BytesIO
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from flask import Flask, Response, flash, get_flashed_messages, redirect, render_template, request, url_for


app = Flask(__name__)
app.secret_key = "northstar-hospital-local-dashboard"

DB_PATH = Path(__file__).with_name("hospital_dashboard.db")
DEPARTMENT_BED_WEIGHTS = {
	"Cardiology": 45,
	"Neurology": 35,
	"Orthopedics": 55,
	"Pediatrics": 40,
	"General Medicine": 65,
}
DEPARTMENTS = list(DEPARTMENT_BED_WEIGHTS)
COLORS = {
	"navy": "#071A35",
	"teal": "#E5B323",
	"blue": "#102B50",
	"light_blue": "#F5D36A",
	"mint": "#DCE4EF",
	"coral": "#B98B18",
	"muted": "#68778D",
}
CHART_COLORS = [COLORS["navy"], COLORS["teal"], COLORS["blue"], COLORS["light_blue"], "#8A9BB3", "#DCE4EF"]
PATIENT_DATA_PATH = Path(__file__).with_name("patient data.csv")
PATIENT_ANALYTICS_COLUMNS = (
	"patient_id", "age", "gender", "condition", "procedure", "cost",
	"length_of_stay", "readmission", "outcome", "satisfaction",
)
PATIENT_DISPLAY_COLUMNS = {
	"patient_id": "Patient ID",
	"age": "Age",
	"gender": "Gender",
	"condition": "Condition",
	"procedure": "Procedure",
	"cost": "Cost",
	"length_of_stay": "Length of Stay",
	"readmission": "Readmission",
	"outcome": "Outcome",
	"satisfaction": "Satisfaction",
}
AGE_GROUPS = ["20-29", "30-39", "40-49", "50-59", "60-69", "70-79"]
AGE_GROUP_BINS = [20, 30, 40, 50, 60, 70, 80]
NAVIGATION = {
	"dashboard": ("Dashboard Overview", "dashboard"),
	"patients": ("Patient Management", "patients"),
	"admissions": ("Patient Admissions", "admissions"),
	"discharges": ("Patient Discharges", "discharges"),
	"beds": ("Bed Management", "beds"),
	"departments": ("Department Analysis", "departments"),
	"analytics": ("Healthcare Analytics", "analytics"),
	"reports": ("KPI Reports", "reports"),
	"upload": ("Data Upload", "upload"),
	"settings": ("Settings", "settings"),
}
ANALYTICS_MODULES = [
	{
		"key": "dashboard", "label": "Executive Overview", "endpoint": "dashboard",
		"title": "Hospital Patient Analytics",
		"description": "A data-led overview of patient demographics, care, treatment costs and outcomes.",
	},
	{
		"key": "demographics", "label": "Patient Demographics", "endpoint": "patient_demographics",
		"title": "Patient Demographics",
		"description": "Explore patient age groups, gender distribution and demographic summaries.",
	},
	{
		"key": "disease-treatment", "label": "Disease & Treatment", "endpoint": "disease_treatment",
		"title": "Disease & Treatment Analysis",
		"description": "Review medical conditions, procedures, treatment costs and length of stay.",
	},
	{
		"key": "financial", "label": "Financial Analysis", "endpoint": "financial_analysis",
		"title": "Financial Analysis",
		"description": "Compare patient treatment costs across medical conditions and procedures.",
	},
	{
		"key": "outcomes", "label": "Outcomes & Readmission", "endpoint": "outcome_analysis",
		"title": "Patient Outcomes & Readmission",
		"description": "Review recorded outcomes and readmission patterns across conditions.",
	},
	{
		"key": "satisfaction", "label": "Patient Satisfaction", "endpoint": "satisfaction_analysis",
		"title": "Patient Satisfaction",
		"description": "Explore recorded satisfaction scores by rating, condition and procedure.",
	},
	{
		"key": "patient-records", "label": "Patient Records", "endpoint": "patient_records",
		"title": "Patient Records",
		"description": "Search, filter, sort and export the patient records in the provided dataset.",
	},
]


def get_connection() -> sqlite3.Connection:
	connection = sqlite3.connect(DB_PATH)
	connection.execute(
		"""CREATE TABLE IF NOT EXISTS admissions (
			record_id INTEGER PRIMARY KEY AUTOINCREMENT,
			patient_id TEXT NOT NULL,
			age INTEGER NOT NULL,
			gender TEXT NOT NULL,
			department TEXT NOT NULL,
			admission_date TEXT NOT NULL,
			discharge_date TEXT,
			diagnosis_category TEXT NOT NULL,
			treatment_status TEXT NOT NULL,
			readmitted INTEGER NOT NULL DEFAULT 0,
			satisfaction REAL
		)"""
	)
	connection.execute("CREATE TABLE IF NOT EXISTS dataset_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
	connection.commit()
	return connection


def create_synthetic_data() -> pd.DataFrame:
	generator = random.Random(41)
	today = date.today()
	departments = {
		"Cardiology": ["Heart disease", "Hypertension", "Heart failure"],
		"Neurology": ["Stroke", "Migraine", "Seizure disorder"],
		"Orthopedics": ["Fracture", "Osteoarthritis", "Joint injury"],
		"Pediatrics": ["Respiratory infection", "Asthma", "Dehydration"],
		"General Medicine": ["Diabetes", "Pneumonia", "Kidney infection", "Hypertension"],
	}
	records = []
	for _ in range(420):
		patient_number = generator.randint(1, 320)
		department = generator.choice(DEPARTMENTS)
		admission = today - timedelta(days=generator.randint(0, 364))
		stay_days = generator.randint(1, 14)
		still_admitted = admission + timedelta(days=stay_days) > today and generator.random() < 0.7
		discharge = None if still_admitted else admission + timedelta(days=stay_days)
		if discharge and discharge > today:
			discharge = today
		records.append({
			"patient_id": f"P-{patient_number:04d}",
			"age": generator.randint(1, 94),
			"gender": generator.choice(["Female", "Male", "Non-binary", "Not reported"]),
			"department": department,
			"admission_date": admission.isoformat(),
			"discharge_date": discharge.isoformat() if discharge else None,
			"diagnosis_category": generator.choice(departments[department]),
			"treatment_status": "Inpatient" if still_admitted else generator.choice(["Discharged", "Follow-up"]),
			"readmitted": int(not still_admitted and generator.random() < 0.14),
			"satisfaction": None if still_admitted else generator.randint(2, 5),
		})
	return pd.DataFrame(records)


def save_records(records: pd.DataFrame, source: str, append: bool = False) -> None:
	connection = get_connection()
	rows = []
	for row in records.to_dict("records"):
		admission = pd.Timestamp(row["admission_date"]).date().isoformat()
		discharge_value = row["discharge_date"]
		discharge = None if pd.isna(discharge_value) else pd.Timestamp(discharge_value).date().isoformat()
		satisfaction_value = row["satisfaction"]
		satisfaction = None if pd.isna(satisfaction_value) else float(satisfaction_value)
		rows.append((
			str(row["patient_id"]), int(row["age"]), str(row["gender"]), str(row["department"]),
			admission, discharge, str(row["diagnosis_category"]), str(row["treatment_status"]),
			int(bool(row["readmitted"])), satisfaction,
		))
	with connection:
		if not append:
			connection.execute("DELETE FROM admissions")
		connection.executemany(
			"""INSERT INTO admissions (
				patient_id, age, gender, department, admission_date, discharge_date,
				diagnosis_category, treatment_status, readmitted, satisfaction
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
			rows,
		)
		connection.execute(
			"INSERT OR REPLACE INTO dataset_meta (key, value) VALUES ('source', ?)",
			("Combined de-identified dataset" if append else source,),
		)
	connection.close()


def load_records() -> tuple[pd.DataFrame, str]:
	connection = get_connection()
	count = connection.execute("SELECT COUNT(*) FROM admissions").fetchone()[0]
	if count == 0:
		records = pd.DataFrame(columns=[
			"patient_id", "age", "gender", "department", "admission_date", "discharge_date",
			"diagnosis_category", "treatment_status", "readmitted", "satisfaction",
		])
	else:
		records = pd.read_sql_query(
			"""SELECT patient_id, age, gender, department, admission_date, discharge_date,
					  diagnosis_category, treatment_status, readmitted, satisfaction
			   FROM admissions ORDER BY admission_date DESC""",
			connection,
		)
	source_row = connection.execute("SELECT value FROM dataset_meta WHERE key = 'source'").fetchone()
	connection.close()
	for column in ("admission_date", "discharge_date"):
		records[column] = pd.to_datetime(records[column], errors="coerce")
	records["readmitted"] = records["readmitted"].astype(bool)
	records["satisfaction"] = pd.to_numeric(records["satisfaction"], errors="coerce")
	source = source_row[0] if source_row else ("No patient records available" if records.empty else "Local SQLite dataset")
	return records, source


def normalize_upload(uploaded_file) -> pd.DataFrame:
	raw = pd.read_excel(uploaded_file) if uploaded_file.filename.lower().endswith((".xlsx", ".xls")) else pd.read_csv(uploaded_file)
	if raw.empty:
		raise ValueError("The uploaded file has no patient records.")
	raw.columns = [re.sub(r"[^a-z0-9]+", "_", str(column).strip().lower()).strip("_") for column in raw.columns]
	aliases = {
		"age": ["age", "patient_age"], "gender": ["gender", "sex"],
		"department": ["department", "department_name", "unit"],
		"admission_date": ["admission_date", "date_of_admission", "admit_date", "admission"],
		"discharge_date": ["discharge_date", "date_of_discharge", "discharge"],
		"diagnosis_category": ["diagnosis_category", "diagnosis", "condition"],
		"treatment_status": ["treatment_status", "status", "outcome"],
		"readmitted": ["readmitted", "readmission", "readmission_flag"],
		"satisfaction": ["satisfaction", "satisfaction_score", "patient_satisfaction"],
	}
	rename = {}
	for target, candidates in aliases.items():
		match = next((candidate for candidate in candidates if candidate in raw.columns), None)
		if match:
			rename[match] = target
	raw = raw.rename(columns=rename)
	missing = [column for column in ["age", "gender", "department", "admission_date"] if column not in raw.columns]
	if missing:
		raise ValueError("Missing required columns: " + ", ".join(missing) + ". Required: age, gender, department, admission_date.")
	normalized = pd.DataFrame(index=raw.index)
	normalized["age"] = pd.to_numeric(raw["age"], errors="coerce")
	if normalized["age"].isna().any() or ((normalized["age"] < 0) | (normalized["age"] > 120)).any():
		raise ValueError("Age values must be numeric and between 0 and 120.")
	normalized["age"] = normalized["age"].astype(int)
	for column in ("gender", "department"):
		normalized[column] = raw[column].astype("string").str.strip()
		if normalized[column].isna().any() or normalized[column].eq("").any():
			raise ValueError(f"Every record must have a non-empty {column} value.")
	normalized["department"] = normalized["department"].str.replace(r"\s+", " ", regex=True).str.title()
	normalized["admission_date"] = pd.to_datetime(raw["admission_date"], errors="coerce")
	if normalized["admission_date"].isna().any():
		raise ValueError("Admission dates contain missing or invalid values.")
	normalized["discharge_date"] = pd.to_datetime(raw["discharge_date"], errors="coerce") if "discharge_date" in raw.columns else pd.NaT
	if (normalized["discharge_date"].notna() & (normalized["discharge_date"] < normalized["admission_date"])).any():
		raise ValueError("A discharge date cannot be earlier than its admission date.")
	for column, default in (("diagnosis_category", "Not specified"), ("treatment_status", "Discharged")):
		normalized[column] = raw[column].fillna(default).astype(str).str.strip().replace("", default) if column in raw.columns else default
	if "readmitted" in raw.columns:
		values = raw["readmitted"].fillna("no").astype(str).str.strip().str.lower()
		accepted = {"yes": True, "y": True, "true": True, "1": True, "no": False, "n": False, "false": False, "0": False, "": False}
		unknown = sorted(set(values) - set(accepted))
		if unknown:
			raise ValueError("Readmission values must be yes/no or true/false.")
		normalized["readmitted"] = values.map(accepted).astype(bool)
	else:
		normalized["readmitted"] = False
	if "satisfaction" in raw.columns:
		normalized["satisfaction"] = pd.to_numeric(raw["satisfaction"], errors="coerce")
		invalid = normalized["satisfaction"].notna() & ~normalized["satisfaction"].between(1, 5)
		if invalid.any():
			raise ValueError("Satisfaction scores must be between 1 and 5.")
	else:
		normalized["satisfaction"] = float("nan")
	normalized.insert(0, "patient_id", [f"P-{index:04d}" for index in range(1, len(normalized) + 1)])
	return normalized[["patient_id", "age", "gender", "department", "admission_date", "discharge_date", "diagnosis_category", "treatment_status", "readmitted", "satisfaction"]]


def append_import(records: pd.DataFrame) -> int:
	connection = get_connection()
	current_count = connection.execute("SELECT COUNT(*) FROM admissions").fetchone()[0]
	connection.close()
	if current_count:
		existing, _ = load_records()
		current_ids = pd.to_numeric(existing["patient_id"].str.extract(r"(\d+)")[0], errors="coerce")
		first_number = int(current_ids.max()) + 1 if current_ids.notna().any() else 1
	else:
		first_number = 1
	imported = records.copy()
	imported["patient_id"] = [f"P-{number:04d}" for number in range(first_number, first_number + len(imported))]
	save_records(imported, "Uploaded dataset (de-identified)", append=True)
	return len(imported)


def allocate_beds(total_beds: int, departments: list[str]) -> dict[str, int]:
	names = sorted(set(DEPARTMENTS) | set(departments))
	weights = {name: DEPARTMENT_BED_WEIGHTS.get(name, 10) for name in names}
	total_weight = sum(weights.values())
	exact = {name: total_beds * weight / total_weight for name, weight in weights.items()} if total_weight else {}
	result = {name: int(value) for name, value in exact.items()}
	remaining = total_beds - sum(result.values())
	for name in sorted(names, key=lambda item: exact[item] - result[item], reverse=True)[:remaining]:
		result[name] += 1
	return result


def rate(numerator, denominator) -> float:
	return 100 * numerator / denominator if denominator else 0.0


def patient_status(records: pd.DataFrame) -> pd.Series:
	status = records["treatment_status"].astype("string").str.lower()
	pending = status.str.contains("pending|follow", na=False)
	discharged = records["discharge_date"].notna() | status.str.contains("discharg|complete|closed", na=False)
	return pd.Series("Admitted", index=records.index).mask(pending, "Pending").mask(discharged & ~pending, "Discharged")


def patient_table(records: pd.DataFrame) -> pd.DataFrame:
	view = records.copy()
	view["Patient Name"] = view["patient_id"].str.replace("P-", "Patient ", regex=False)
	view["Patient Status"] = patient_status(view)
	view = view.rename(columns={
		"patient_id": "Patient ID", "age": "Age", "gender": "Gender", "department": "Department",
		"admission_date": "Admission Date", "discharge_date": "Discharge Date",
		"diagnosis_category": "Diagnosis Category",
	})
	view["Admission Date"] = view["Admission Date"].dt.strftime("%Y-%m-%d")
	view["Discharge Date"] = view["Discharge Date"].dt.strftime("%Y-%m-%d").fillna("In care")
	return view[["Patient ID", "Patient Name", "Age", "Gender", "Department", "Admission Date", "Discharge Date", "Diagnosis Category", "Patient Status"]]


def load_patient_analytics_dataset() -> pd.DataFrame:
	raw = pd.read_csv(PATIENT_DATA_PATH, dtype="string")
	raw.columns = [
		re.sub(r"[^a-z0-9]+", "_", str(column).strip().lower()).strip("_")
		for column in raw.columns
	]
	missing = [column for column in PATIENT_ANALYTICS_COLUMNS if column not in raw.columns]
	if missing:
		raise ValueError("Patient dataset is missing required columns: " + ", ".join(missing))

	records = raw.loc[:, PATIENT_ANALYTICS_COLUMNS].copy()
	records["patient_id"] = records["patient_id"].str.strip().replace("", pd.NA)
	for column in ("age", "cost", "length_of_stay", "satisfaction"):
		records[column] = pd.to_numeric(records[column], errors="coerce")
	for column in ("gender", "condition", "procedure", "outcome"):
		records[column] = (
			records[column].astype("string").str.strip()
			.replace("", pd.NA).fillna("Not reported")
		)

	readmission_values = records["readmission"].astype("string").str.strip()
	readmission_lower = readmission_values.str.lower()
	readmission_map = {
		"yes": "Yes", "y": "Yes", "true": "Yes", "1": "Yes",
		"no": "No", "n": "No", "false": "No", "0": "No",
	}
	normalized_readmission = readmission_lower.map(readmission_map)
	unknown_readmission = readmission_values.notna() & normalized_readmission.isna()
	normalized_readmission.loc[unknown_readmission] = readmission_values.loc[unknown_readmission]
	records["readmission"] = normalized_readmission.fillna("Not reported")
	return records


def filter_patient_analytics_records(records: pd.DataFrame, args):
	filtered = records.copy()
	options = {
		"gender": set(records["gender"].dropna().tolist()),
		"condition": set(records["condition"].dropna().tolist()),
		"procedure": set(records["procedure"].dropna().tolist()),
		"outcome": set(records["outcome"].dropna().tolist()),
		"readmission": set(records["readmission"].dropna().tolist()),
	}
	active_filters = {
		"patient_id": str(args.get("patient_id", "")).strip(),
		"age_range": str(args.get("age_range", "")).strip(),
	}
	for key, valid_values in options.items():
		value = str(args.get(key, "")).strip()
		active_filters[key] = value if value in valid_values else ""

	if active_filters["patient_id"]:
		patient_ids = filtered["patient_id"].fillna("").astype("string")
		patient_mask = patient_ids.str.contains(
			re.escape(active_filters["patient_id"]), case=False, na=False
		)
		filtered = filtered.loc[patient_mask]

	if active_filters["age_range"] in AGE_GROUPS:
		age_group = pd.cut(
			filtered["age"], bins=AGE_GROUP_BINS, labels=AGE_GROUPS, right=False
		)
		filtered = filtered.loc[age_group.astype("string").eq(active_filters["age_range"]).fillna(False)]
	elif active_filters["age_range"] == "Outside age groups":
		age_group = pd.cut(
			filtered["age"], bins=AGE_GROUP_BINS, labels=AGE_GROUPS, right=False
		)
		filtered = filtered.loc[age_group.isna()]
	elif active_filters["age_range"]:
		active_filters["age_range"] = ""

	for key in ("gender", "condition", "procedure", "outcome", "readmission"):
		if active_filters[key]:
			filtered = filtered.loc[filtered[key] == active_filters[key]]
	return filtered, active_filters


def format_patient_number(value, decimals=0) -> str:
	if pd.isna(value):
		return "—"
	return f"{float(value):,.{decimals}f}"


def patient_records_for_display(records: pd.DataFrame) -> list[dict[str, str]]:
	display_records = []
	for row in records.to_dict("records"):
		display_records.append({
			"Patient ID": "—" if pd.isna(row["patient_id"]) else str(row["patient_id"]),
			"Age": format_patient_number(row["age"]),
			"Gender": str(row["gender"]),
			"Condition": str(row["condition"]),
			"Procedure": str(row["procedure"]),
			"Cost": format_patient_number(row["cost"]),
			"Length of Stay": format_patient_number(row["length_of_stay"]),
			"Readmission": str(row["readmission"]),
			"Outcome": str(row["outcome"]),
			"Satisfaction": format_patient_number(row["satisfaction"], 1),
		})
	return display_records


def style_patient_analytics_chart(figure, height=320):
	figure.update_layout(
		height=height,
		template="plotly_white",
		margin=dict(l=12, r=12, t=48, b=14),
		font=dict(family="Inter, Aptos, Segoe UI, sans-serif", color=COLORS["navy"], size=11),
		title=dict(font=dict(size=14, color=COLORS["navy"])),
		paper_bgcolor="rgba(0,0,0,0)",
		plot_bgcolor="rgba(0,0,0,0)",
		legend=dict(font=dict(size=10), bgcolor="rgba(255,255,255,0)"),
	)
	figure.update_xaxes(showgrid=False, linecolor="#DCE2EC", tickfont=dict(size=10))
	figure.update_yaxes(showgrid=True, gridcolor="#E9EDF3", zeroline=False, tickfont=dict(size=10))
	return figure


def patient_donut_chart(records: pd.DataFrame, column: str, title: str, height=320):
	counts = records[column].value_counts().rename_axis(column).reset_index(name="Patients")
	if counts.empty:
		figure = go.Figure()
	else:
		figure = px.pie(
			counts,
			names=column,
			values="Patients",
			title=title,
			hole=0.58,
			color_discrete_sequence=CHART_COLORS,
		)
		figure.update_traces(
			textinfo="percent",
			textposition="inside",
			hovertemplate="<b>%{label}</b><br>Patients: %{value}<br>Share: %{percent}<extra></extra>",
		)
	figure.update_layout(
		title=title,
		legend=dict(
			orientation="v", yanchor="middle", y=0.5,
			xanchor="right", x=1, font=dict(size=10),
		),
	)
	return style_patient_analytics_chart(figure, height=height).to_json()


def patient_age_line_chart(summary: pd.DataFrame, column: str, title: str, color: str, y_title: str):
	figure = px.line(
		summary,
		x="Age Group",
		y=column,
		title=title,
		markers=True,
		category_orders={"Age Group": AGE_GROUPS},
		color_discrete_sequence=[color],
	)
	figure.update_traces(
		name=y_title, showlegend=True, line=dict(width=2.5),
		hovertemplate="<b>%{x}</b><br>" + y_title + ": %{y:,.2f}<extra></extra>",
	)
	figure.update_layout(legend=dict(orientation="h", y=1.02, x=1, xanchor="right"))
	figure.update_yaxes(title=y_title, tickformat=",.2f")
	return style_patient_analytics_chart(figure, height=300).to_json()


def patient_condition_bar_chart(
	summary: pd.DataFrame, value_column: str, title: str, x_title: str,
	color: str, text_format=",.0f", height=360,
):
	ordered = summary.sort_values(value_column, ascending=True, na_position="first")
	figure = px.bar(
		ordered,
		x=value_column,
		y="condition",
		orientation="h",
		title=title,
		color_discrete_sequence=[color],
	)
	figure.update_traces(
		texttemplate="%{x:" + text_format + "}",
		textposition="outside",
		cliponaxis=False,
		hovertemplate="<b>%{y}</b><br>" + x_title + ": %{x:,.2f}<extra></extra>",
	)
	figure.update_layout(showlegend=False)
	figure.update_xaxes(title=x_title, tickformat=text_format)
	figure.update_yaxes(title="Condition", automargin=True)
	return style_patient_analytics_chart(figure, height=height).to_json()


def patient_bar_chart(
	frame: pd.DataFrame, category: str, value: str, title: str,
	colors: list[str], height=320, horizontal=True,
):
	figure = px.bar(
		frame,
		x=value if horizontal else category,
		y=category if horizontal else value,
		orientation="h" if horizontal else "v",
		title=title,
		color_discrete_sequence=colors,
	)
	figure.update_layout(showlegend=False)
	figure.update_traces(
		hovertemplate="<b>%{y}</b><br>Value: %{x:,.2f}<extra></extra>" if horizontal
		else "<b>%{x}</b><br>Value: %{y:,.2f}<extra></extra>"
	)
	if horizontal:
		figure.update_yaxes(title=None, automargin=True)
		figure.update_xaxes(title=None)
	else:
		figure.update_xaxes(title=None, automargin=True)
		figure.update_yaxes(title=None)
	return style_patient_analytics_chart(figure, height=height).to_json()


def patient_grouped_bar_chart(
	frame: pd.DataFrame, category: str, value: str, group: str,
	title: str, height=320,
):
	figure = px.bar(
		frame,
		x=category,
		y=value,
		color=group,
		barmode="group",
		title=title,
		color_discrete_sequence=CHART_COLORS,
	)
	figure.update_layout(
		legend=dict(orientation="h", y=1.02, x=1, xanchor="right")
	)
	figure.update_traces(hovertemplate="<b>%{x}</b><br>%{fullData.name}: %{y:,.0f}<extra></extra>")
	figure.update_xaxes(title=None, automargin=True)
	figure.update_yaxes(title=None)
	return style_patient_analytics_chart(figure, height=height).to_json()


def patient_summary_table(title: str, frame: pd.DataFrame) -> dict:
	columns = [str(column) for column in frame.columns]
	rows = []
	for record in frame.to_dict("records"):
		formatted = []
		for column in frame.columns:
			value = record[column]
			if pd.isna(value):
				formatted.append("—")
			elif pd.api.types.is_numeric_dtype(frame[column]):
				label = str(column).lower()
				if "rate" in label or "percent" in label:
					formatted.append(f"{float(value):,.1f}%")
				elif float(value).is_integer():
					formatted.append(f"{int(value):,}")
				elif "stay" in label or "satisfaction" in label or "average" in label:
					formatted.append(f"{float(value):,.2f}")
				else:
					formatted.append(f"{float(value):,.2f}")
			else:
				formatted.append(str(value))
		rows.append(formatted)
	return {"title": title, "columns": columns, "rows": rows}


def get_patient_analytics_context(page_key="dashboard"):
	records = load_patient_analytics_dataset()
	filtered, active_filters = filter_patient_analytics_records(records, request.args)
	record_count = len(filtered)

	valid_costs = filtered["cost"].dropna()
	valid_stays = filtered["length_of_stay"].dropna()
	valid_satisfaction = filtered["satisfaction"].dropna()
	readmission_count = int(filtered["readmission"].eq("Yes").sum())
	readmission_rate = rate(readmission_count, record_count)
	outcome_counts = filtered["outcome"].value_counts()
	recovered_count = int(outcome_counts.get("Recovered", 0))
	stable_count = int(outcome_counts.get("Stable", 0))

	condition_summary = filtered.groupby("condition", sort=False).agg(
		patient_count=("condition", "size"),
		total_cost=("cost", lambda values: values.sum(min_count=1)),
		average_treatment_cost=("cost", "mean"),
		average_length_of_stay=("length_of_stay", "mean"),
		readmission_count=("readmission", lambda values: values.eq("Yes").sum()),
		recovered_count=("outcome", lambda values: values.eq("Recovered").sum()),
		stable_count=("outcome", lambda values: values.eq("Stable").sum()),
		average_satisfaction=("satisfaction", "mean"),
	).reset_index()
	age_groups = pd.cut(
		filtered["age"], bins=AGE_GROUP_BINS, labels=AGE_GROUPS, right=False
	)
	age_frame = filtered.assign(age_group=age_groups)
	age_summary = age_frame.groupby("age_group", observed=True).agg(
		**{"Patient Count": ("age", "size"), "Average Age": ("age", "mean")}
	).reindex(AGE_GROUPS, fill_value=0).rename_axis("Age Group").reset_index()
	age_gender = age_frame.groupby(
		["age_group", "gender"], observed=True
	).size().rename("Patient Count").reset_index().rename(columns={"age_group": "Age Group"})
	gender_summary = filtered.groupby("gender").agg(
		**{"Patient Count": ("gender", "size"), "Average Age": ("age", "mean")}
	).reset_index()
	gender_summary["Patient Share"] = (
		gender_summary["Patient Count"].div(record_count).mul(100) if record_count else 0
	)
	gender_summary = gender_summary.rename(columns={"gender": "Gender"})

	procedure_summary = filtered.groupby("procedure", sort=False).agg(
		patient_count=("procedure", "size"),
		total_cost=("cost", lambda values: values.sum(min_count=1)),
		average_treatment_cost=("cost", "mean"),
		average_length_of_stay=("length_of_stay", "mean"),
		average_satisfaction=("satisfaction", "mean"),
	).reset_index()
	outcome_summary = filtered.groupby("outcome").size().rename("Patient Count").reset_index()
	outcome_summary = outcome_summary.rename(columns={"outcome": "Outcome"})
	outcome_summary["Patient Share"] = (
		outcome_summary["Patient Count"].div(record_count).mul(100) if record_count else 0
	)
	condition_outcomes = condition_summary[
		["condition", "patient_count", "recovered_count", "stable_count", "readmission_count"]
	].copy().rename(columns={
		"condition": "Condition", "patient_count": "Patient Count",
		"recovered_count": "Recovered", "stable_count": "Stable",
		"readmission_count": "Readmissions",
	})
	condition_outcomes["Patient Count"] = pd.to_numeric(
		condition_outcomes["Patient Count"], errors="coerce"
	).fillna(0)
	condition_outcomes["Readmissions"] = pd.to_numeric(
		condition_outcomes["Readmissions"], errors="coerce"
	).fillna(0)
	condition_outcomes["Readmission Rate"] = (
		condition_outcomes["Readmissions"].div(condition_outcomes["Patient Count"]).mul(100)
		.where(condition_outcomes["Patient Count"].ne(0), 0)
	)
	financial_by_condition = condition_summary[
		["condition", "patient_count", "total_cost", "average_treatment_cost"]
	].copy().rename(columns={
		"condition": "Condition", "patient_count": "Patient Count",
		"total_cost": "Total Treatment Cost",
		"average_treatment_cost": "Average Cost per Patient",
	}).sort_values("Total Treatment Cost", ascending=False, na_position="last")
	financial_by_procedure = procedure_summary[
		["procedure", "patient_count", "total_cost", "average_treatment_cost"]
	].copy().rename(columns={
		"procedure": "Procedure", "patient_count": "Patient Count",
		"total_cost": "Total Treatment Cost",
		"average_treatment_cost": "Average Cost per Patient",
	}).sort_values("Total Treatment Cost", ascending=False, na_position="last")
	condition_detail = condition_summary.rename(columns={
		"condition": "Condition", "patient_count": "Patient Count",
		"total_cost": "Total Treatment Cost",
		"average_treatment_cost": "Average Treatment Cost",
		"average_length_of_stay": "Average Length of Stay",
		"readmission_count": "Readmissions", "recovered_count": "Recovered",
		"stable_count": "Stable", "average_satisfaction": "Average Satisfaction",
	}).sort_values("Patient Count", ascending=False)
	procedure_detail = procedure_summary.rename(columns={
		"procedure": "Procedure", "patient_count": "Patient Count",
		"total_cost": "Total Treatment Cost",
		"average_treatment_cost": "Average Treatment Cost",
		"average_length_of_stay": "Average Length of Stay",
		"average_satisfaction": "Average Satisfaction",
	}).sort_values("Patient Count", ascending=False)

	satisfaction_distribution = (
		filtered["satisfaction"].dropna().value_counts().sort_index()
		.rename_axis("Satisfaction Score").rename("Patient Count").reset_index()
	)
	satisfaction_by_condition = condition_summary[
		["condition", "average_satisfaction"]
	].dropna().rename(columns={
		"condition": "Condition", "average_satisfaction": "Average Satisfaction",
	})
	satisfaction_by_procedure = procedure_summary[
		["procedure", "average_satisfaction"]
	].dropna().rename(columns={
		"procedure": "Procedure", "average_satisfaction": "Average Satisfaction",
	})

	charts = {
		"gender": patient_donut_chart(filtered, "gender", "Gender Distribution"),
		"condition-distribution": patient_donut_chart(
			filtered, "condition", "Patient Distribution by Medical Condition", height=330
		),
		"age-count": patient_bar_chart(
			age_summary, "Age Group", "Patient Count", "Patient Count by Age Group",
			[COLORS["navy"]], height=280, horizontal=False,
		),
		"gender-by-age": patient_grouped_bar_chart(
			age_gender, "Age Group", "Patient Count", "gender",
			"Gender-wise Patient Analysis by Age Group", height=300,
		),
		"procedure-count": patient_bar_chart(
			procedure_summary.sort_values("patient_count"),
			"procedure", "patient_count", "Patient Count by Procedure",
			[COLORS["teal"]], height=360,
		),
		"cost-by-age": patient_age_line_chart(
			pd.DataFrame({
				"Age Group": AGE_GROUPS,
				"Average Treatment Cost": age_frame.groupby("age_group", observed=True)["cost"].mean().reindex(AGE_GROUPS).to_numpy(),
			}),
			"Average Treatment Cost", "Average Treatment Cost by Age Group",
			COLORS["navy"], "Average treatment cost",
		),
		"stay-by-age": patient_age_line_chart(
			pd.DataFrame({
				"Age Group": AGE_GROUPS,
				"Average Length of Stay": age_frame.groupby("age_group", observed=True)["length_of_stay"].mean().reindex(AGE_GROUPS).to_numpy(),
			}),
			"Average Length of Stay", "Average Length of Stay by Age Group",
			COLORS["blue"], "Average length of stay (days)",
		),
		"cost-by-condition": patient_condition_bar_chart(
			condition_summary, "total_cost", "Treatment Cost by Medical Condition",
			"Total treatment cost", COLORS["teal"], text_format=",.0f", height=420,
		),
		"stay-by-condition": patient_condition_bar_chart(
			condition_summary, "average_length_of_stay", "Average Length of Stay by Medical Condition",
			"Average length of stay (days)", COLORS["blue"], text_format=",.1f", height=420,
		),
		"cost-by-procedure": patient_bar_chart(
			financial_by_procedure.sort_values("Total Treatment Cost", na_position="first"),
			"Procedure", "Total Treatment Cost", "Treatment Cost by Procedure",
			[COLORS["teal"]], height=380,
		),
		"outcome-by-condition": patient_grouped_bar_chart(
			condition_outcomes.melt(
				id_vars=["Condition"], value_vars=["Recovered", "Stable"],
				var_name="Outcome", value_name="Outcome Count",
			).rename(columns={"Outcome Count": "Patient Count"}),
			"Condition", "Patient Count", "Outcome",
			"Recorded Outcomes by Condition", height=380,
		),
		"readmission-rate-by-condition": patient_bar_chart(
			condition_outcomes.sort_values("Readmission Rate"),
			"Condition", "Readmission Rate", "Readmission Rate by Condition",
			[COLORS["coral"]], height=360,
		),
		"satisfaction-distribution": patient_bar_chart(
			satisfaction_distribution, "Satisfaction Score", "Patient Count",
			"Satisfaction Score Distribution", [COLORS["blue"]], height=280,
			horizontal=False,
		),
		"satisfaction-by-condition": patient_bar_chart(
			satisfaction_by_condition.sort_values("Average Satisfaction"),
			"Condition", "Average Satisfaction", "Average Satisfaction by Condition",
			[COLORS["blue"]], height=360,
		),
		"satisfaction-by-procedure": patient_bar_chart(
			satisfaction_by_procedure.sort_values("Average Satisfaction"),
			"Procedure", "Average Satisfaction", "Average Satisfaction by Procedure",
			[COLORS["teal"]], height=360,
		),
	}

	page_kpis = {
		"dashboard": [
			{"label": "Total Patients", "value": f"{record_count:,}"},
			{"label": "Total Treatment Cost", "value": format_patient_number(valid_costs.sum(min_count=1) if not filtered.empty else 0)},
			{"label": "Average Treatment Cost", "value": format_patient_number(valid_costs.mean(), 2) if not valid_costs.empty else "—"},
			{"label": "Average Length of Stay", "value": f"{format_patient_number(valid_stays.mean(), 1)} days" if not valid_stays.empty else "—"},
			{"label": "Readmission Rate", "value": f"{readmission_rate:.1f}%"},
			{"label": "Average Patient Satisfaction", "value": f"{format_patient_number(valid_satisfaction.mean(), 1)} / 5" if not valid_satisfaction.empty else "—"},
		],
		"demographics": [
			{"label": "Patients in View", "value": f"{record_count:,}"},
			{"label": "Female Patients", "value": f"{int(filtered['gender'].eq('Female').sum()):,}"},
			{"label": "Male Patients", "value": f"{int(filtered['gender'].eq('Male').sum()):,}"},
			{"label": "Average Age", "value": f"{format_patient_number(filtered['age'].mean(), 1)} years" if not filtered["age"].dropna().empty else "—"},
		],
		"disease-treatment": [
			{"label": "Patients in View", "value": f"{record_count:,}"},
			{"label": "Conditions", "value": f"{condition_summary['condition'].nunique():,}"},
			{"label": "Procedures", "value": f"{procedure_summary['procedure'].nunique():,}"},
			{"label": "Average Length of Stay", "value": f"{format_patient_number(valid_stays.mean(), 1)} days" if not valid_stays.empty else "—"},
		],
		"financial": [
			{"label": "Total Treatment Cost", "value": format_patient_number(valid_costs.sum(min_count=1) if not filtered.empty else 0)},
			{"label": "Average Cost per Patient", "value": format_patient_number(valid_costs.mean(), 2) if not valid_costs.empty else "—"},
			{"label": "Highest Treatment Cost", "value": format_patient_number(valid_costs.max(), 2) if not valid_costs.empty else "—"},
			{"label": "Lowest Treatment Cost", "value": format_patient_number(valid_costs.min(), 2) if not valid_costs.empty else "—"},
		],
		"outcomes": [
			{"label": "Readmission Rate", "value": f"{readmission_rate:.1f}%"},
			{"label": "Readmitted Patients", "value": f"{readmission_count:,}"},
			{"label": "Recovered", "value": f"{recovered_count:,}"},
			{"label": "Stable", "value": f"{stable_count:,}"},
		],
		"satisfaction": [
			{"label": "Average Satisfaction", "value": f"{format_patient_number(valid_satisfaction.mean(), 2)} / 5" if not valid_satisfaction.empty else "—"},
			{"label": "Ratings Recorded", "value": f"{len(valid_satisfaction):,}"},
			{"label": "Highest Recorded Rating", "value": format_patient_number(valid_satisfaction.max(), 1) if not valid_satisfaction.empty else "—"},
			{"label": "Lowest Recorded Rating", "value": format_patient_number(valid_satisfaction.min(), 1) if not valid_satisfaction.empty else "—"},
		],
		"patient-records": [
			{"label": "Records in View", "value": f"{record_count:,}"},
			{"label": "Dataset Records", "value": f"{len(records):,}"},
			{"label": "Ratings Recorded", "value": f"{len(valid_satisfaction):,}"},
		],
	}

	module_sections = {
		"dashboard": [],
		"demographics": [
			{
				"eyebrow": "AGE AND GENDER",
				"title": "Demographic Analysis",
				"charts": [
					{"id": "gender", "label": "Gender Distribution"},
					{"id": "age-count", "label": "Patient Count by Age Group"},
					{"id": "gender-by-age", "label": "Gender-wise Patient Analysis by Age Group"},
				],
				"tables": [
					patient_summary_table("Age Group Summary", age_summary),
					patient_summary_table("Gender Summary", gender_summary),
				],
			},
		],
		"disease-treatment": [
			{
				"eyebrow": "CONDITIONS AND PROCEDURES",
				"title": "Disease & Treatment Analysis",
				"charts": [
					{"id": "condition-distribution", "label": "Patient Distribution by Medical Condition"},
					{"id": "procedure-count", "label": "Patient Count by Procedure"},
					{"id": "cost-by-condition", "label": "Treatment Cost by Medical Condition"},
					{"id": "stay-by-condition", "label": "Average Length of Stay by Medical Condition"},
				],
				"tables": [
					patient_summary_table("Condition-wise Patient Summary", condition_detail),
					patient_summary_table("Procedure-wise Patient Summary", procedure_detail),
				],
			},
		],
		"financial": [
			{
				"eyebrow": "TREATMENT COSTS",
				"title": "Financial Summary",
				"charts": [
					{"id": "cost-by-condition", "label": "Treatment Cost by Medical Condition"},
					{"id": "cost-by-procedure", "label": "Treatment Cost by Procedure"},
				],
				"tables": [
					patient_summary_table("Financial Summary by Condition", financial_by_condition),
					patient_summary_table("Financial Summary by Procedure", financial_by_procedure),
				],
			},
		],
		"outcomes": [
			{
				"eyebrow": "RECORDED PATIENT OUTCOMES",
				"title": "Outcome & Readmission Analysis",
				"charts": [
					{"id": "outcome-by-condition", "label": "Recorded Outcomes by Condition"},
					{"id": "readmission-rate-by-condition", "label": "Readmission Rate by Condition"},
				],
				"tables": [
					patient_summary_table("Patient Outcome Summary", outcome_summary),
					patient_summary_table("Condition-wise Outcome & Readmission Summary", condition_outcomes),
				],
			},
		],
		"satisfaction": [
			{
				"eyebrow": "RECORDED SATISFACTION SCORES",
				"title": "Patient Satisfaction Analysis",
				"charts": [
					{"id": "satisfaction-distribution", "label": "Satisfaction Score Distribution"},
					{"id": "satisfaction-by-condition", "label": "Average Satisfaction by Condition"},
					{"id": "satisfaction-by-procedure", "label": "Average Satisfaction by Procedure"},
				],
				"tables": [
					patient_summary_table("Satisfaction by Condition", satisfaction_by_condition),
					patient_summary_table("Satisfaction by Procedure", satisfaction_by_procedure),
				],
			},
		],
		"patient-records": [],
	}
	visible_chart_keys = {
		"dashboard": [
			"gender", "condition-distribution", "cost-by-age", "stay-by-age",
			"cost-by-condition", "stay-by-condition",
		],
		"demographics": ["gender", "age-count", "gender-by-age"],
		"disease-treatment": [
			"condition-distribution", "procedure-count", "cost-by-condition", "stay-by-condition",
		],
		"financial": ["cost-by-condition", "cost-by-procedure"],
		"outcomes": ["outcome-by-condition", "readmission-rate-by-condition"],
		"satisfaction": [
			"satisfaction-distribution", "satisfaction-by-condition", "satisfaction-by-procedure",
		],
		"patient-records": [],
	}
	filter_options = {
		"age_ranges": AGE_GROUPS + ["Outside age groups"],
		"genders": sorted(records["gender"].unique().tolist()),
		"conditions": sorted(records["condition"].unique().tolist()),
		"procedures": sorted(records["procedure"].unique().tolist()),
		"outcomes": sorted(records["outcome"].unique().tolist()),
		"readmissions": sorted(records["readmission"].unique().tolist()),
	}
	export_filter_query = {
		key: value for key, value in active_filters.items() if value
	}
	module = next((item for item in ANALYTICS_MODULES if item["key"] == page_key), ANALYTICS_MODULES[0])
	selected_charts = {key: charts[key] for key in visible_chart_keys[page_key]}
	return {
		"page_key": page_key,
		"page_title": module["title"],
		"page_description": module["description"],
		"nav_modules": ANALYTICS_MODULES,
		"today": date.today(),
		"kpis": page_kpis[page_key],
		"charts": selected_charts,
		"module_sections": module_sections[page_key],
		"filter_options": filter_options,
		"filters": active_filters,
		"filter_query": export_filter_query,
		"patient_records": patient_records_for_display(filtered),
		"records_count": record_count,
		"dataset_count": len(records),
		"flash_message": None,
	}


def build_department_summary(filtered, admissions, discharges, date_end, total_beds, departments):
	rows = []
	for department in sorted(set(DEPARTMENTS) | set(departments)):
		department_admissions = admissions[admissions["department"] == department]
		department_discharges = discharges[discharges["department"] == department]
		active = filtered[
			(filtered["department"] == department)
			& filtered["admission_date"].dt.normalize().le(pd.Timestamp(date_end))
			& (filtered["discharge_date"].isna() | filtered["discharge_date"].dt.normalize().gt(pd.Timestamp(date_end)))
		]
		capacity = allocate_beds(total_beds, departments).get(department, 0)
		scores = department_admissions["satisfaction"].dropna()
		stay = (department_discharges["discharge_date"] - department_discharges["admission_date"]).dt.days.mean() if len(department_discharges) else 0
		rows.append({
			"Department": department, "Patients": department_admissions["patient_id"].nunique(),
			"Admissions": len(department_admissions), "Discharges": len(department_discharges),
			"Occupied beds": active["patient_id"].nunique(), "Bed capacity": capacity,
			"Occupancy": f"{rate(active['patient_id'].nunique(), capacity):.1f}%",
			"Positive feedback": f"{rate((scores >= 4).sum(), scores.notna().sum()):.1f}%",
			"Avg. stay": f"{stay:.1f} days",
		})
	return pd.DataFrame(rows)


def apply_chart_style(figure, height=320):
	figure.update_layout(
		height=height, template="plotly_white", margin=dict(l=8, r=8, t=42, b=8),
		font=dict(family="Inter, Aptos, Segoe UI, sans-serif", color=COLORS["navy"], size=12),
		title=dict(font=dict(size=14, color=COLORS["navy"])),
		legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
		paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
	)
	figure.update_xaxes(showgrid=False, linecolor="#DCE2EC")
	figure.update_yaxes(showgrid=True, gridcolor="#E9EDF3", zeroline=False)
	return figure


def apply_compact_chart_style(figure, height):
	apply_chart_style(figure, height=height)
	figure.update_layout(
		margin=dict(l=6, r=6, t=26, b=5),
		font=dict(family="Inter, Aptos, Segoe UI, sans-serif", color=COLORS["navy"], size=9),
		title=dict(font=dict(size=11, color=COLORS["navy"])),
	)
	figure.update_xaxes(tickfont=dict(size=9))
	figure.update_yaxes(tickfont=dict(size=9))
	return figure


def excel_bytes(frame: pd.DataFrame, sheet_name="Report") -> bytes:
	buffer = BytesIO()
	with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
		frame.to_excel(writer, index=False, sheet_name=sheet_name[:31])
	return buffer.getvalue()


def dataframe_html(frame: pd.DataFrame) -> str:
	if frame is None or frame.empty:
		return ""
	return frame.to_html(index=False, classes="data-table", border=0, escape=True)


def get_dashboard_context(page_key: str):
	records, data_source = load_records()
	event_dates = pd.concat([records["admission_date"], records["discharge_date"]]).dropna()
	min_event_date = event_dates.min().date() if not event_dates.empty else date.today()
	max_event_date = event_dates.max().date() if not event_dates.empty else date.today()
	today = date.today()
	departments_in_data = sorted(records["department"].dropna().unique().tolist())
	gender_options = sorted(records["gender"].dropna().unique().tolist())
	period_options = ["Today", "Last 7 Days", "Last 30 Days", "Last 3 Months", "Custom Range", "Daily", "Weekly", "Monthly", "Yearly"]
	period = "Last 30 Days" if page_key == "dashboard" else request.args.get("period", "Last 30 Days")
	if period == "Today" or period == "Daily":
		date_start = date_end = today
	elif period in {"Last 7 Days", "Weekly"}:
		date_start, date_end = today - timedelta(days=6), today
	elif period == "Last 30 Days":
		date_start, date_end = today - timedelta(days=29), today
	elif period == "Last 3 Months":
		date_start, date_end = (pd.Timestamp(today) - pd.DateOffset(months=3)).date(), today
	elif period == "Monthly":
		date_start, date_end = today.replace(day=1), today
	elif period == "Yearly":
		date_start, date_end = today.replace(month=1, day=1), today
	else:
		try:
			date_start = pd.Timestamp(request.args.get("start", (today - timedelta(days=29)).isoformat())).date()
			date_end = pd.Timestamp(request.args.get("end", today.isoformat())).date()
		except Exception:
			date_start, date_end = today - timedelta(days=29), today
	if page_key == "dashboard":
		date_start = max(min_event_date, today - timedelta(days=29))
		date_end = today
		department_filter = departments_in_data
		gender_filter = "All genders"
		search_query = ""
		total_beds = 0
	else:
		date_start = max(min_event_date, date_start)
		date_end = min(max_event_date, date_end)
		department_filter = request.args.getlist("department") or departments_in_data
		gender_filter = request.args.get("gender", "All genders")
		search_query = request.args.get("q", "").strip()
		try:
			total_beds = max(1, min(5000, int(request.args.get("beds", 240))))
		except ValueError:
			total_beds = 240

	filtered = records[records["department"].isin(department_filter)].copy()
	selected_beds = sum(allocate_beds(total_beds, departments_in_data).get(name, 0) for name in department_filter) if department_filter else total_beds
	if gender_filter != "All genders":
		filtered = filtered[filtered["gender"] == gender_filter]
	if search_query:
		searchable = filtered[["patient_id", "department", "diagnosis_category", "treatment_status", "gender"]].astype(str)
		searchable["patient_name"] = filtered["patient_id"].str.replace("P-", "Patient ", regex=False)
		mask = searchable.apply(lambda column: column.str.contains(re.escape(search_query), case=False, na=False)).any(axis=1)
		filtered = filtered[mask]
	admission_days = filtered["admission_date"].dt.normalize()
	discharge_days = filtered["discharge_date"].dt.normalize()
	admission_mask = admission_days.between(pd.Timestamp(date_start), pd.Timestamp(date_end))
	discharge_mask = filtered["discharge_date"].notna() & discharge_days.between(pd.Timestamp(date_start), pd.Timestamp(date_end))
	admissions = filtered[admission_mask].copy()
	discharges = filtered[discharge_mask].copy()
	visible_records = filtered[admission_mask | discharge_mask].copy()
	stay_days = (discharges["discharge_date"] - discharges["admission_date"]).dt.days.clip(lower=0)
	patient_count = admissions["patient_id"].nunique()
	admission_count = len(admissions)
	discharge_count = len(discharges)
	positive_feedback = admissions["satisfaction"].ge(4).sum()
	feedback_count = admissions["satisfaction"].notna().sum()
	readmitted_count = discharges["readmitted"].sum()
	patient_state_as_of_end = filtered[
		filtered["admission_date"].dt.normalize().le(pd.Timestamp(date_end))
	].sort_values("admission_date").drop_duplicates("patient_id", keep="last")
	occupied_beds = int(
		patient_state_as_of_end.loc[
			patient_status(patient_state_as_of_end).eq("Admitted"), "patient_id"
		].nunique()
	)
	dashboard_occupied_beds = occupied_beds
	vacant_beds = max(int(selected_beds) - occupied_beds, 0)
	occupancy_rate = rate(occupied_beds, int(selected_beds))
	readmission_rate = rate(readmitted_count, discharge_count)
	average_stay = float(stay_days.mean()) if not stay_days.empty else 0.0
	satisfaction_rate = rate(positive_feedback, feedback_count)
	admission_rate = rate(admission_count, patient_count)

	kpis = []
	if page_key == "dashboard":
		dashboard_occupied_beds = occupied_beds
		latest_patient_records = records[
			records["admission_date"].dt.normalize().le(pd.Timestamp(today))
		].sort_values("admission_date").drop_duplicates("patient_id", keep="last")
		discharged_patients = latest_patient_records[
			patient_status(latest_patient_records).eq("Discharged")
		]
		kpis = [
			{"label": "Total Patients", "value": f"{records['patient_id'].nunique():,}", "help": "Unique patients in the database", "icon": "👥"},
			{"label": "Admitted Patients", "value": f"{dashboard_occupied_beds:,}", "help": "Currently in care, based on admission status", "icon": "⌂"},
			{"label": "Discharged Patients", "value": f"{discharged_patients['patient_id'].nunique():,}", "help": "Patients whose latest admission has a discharged status", "icon": "↗"},
			{"label": "Today's Appointments", "value": "Not tracked", "help": "The existing database has no appointment records", "icon": "◷"},
		]
	elif page_key in {"admissions", "discharges", "beds"}:
		kpis = (
			[
				{"label": "Admissions in period", "value": f"{admission_count:,}", "help": "", "icon": ""},
				{"label": "Unique patients", "value": f"{patient_count:,}", "help": "", "icon": ""},
				{"label": "Departments represented", "value": f"{admissions['department'].nunique():,}", "help": "", "icon": ""},
			] if page_key == "admissions" else
			[
				{"label": "Discharges in period", "value": f"{discharge_count:,}", "help": "", "icon": ""},
				{"label": "Average length of stay", "value": f"{average_stay:.1f} days", "help": "", "icon": ""},
				{"label": "Readmitted patients", "value": f"{int(readmitted_count):,}", "help": "", "icon": ""},
			] if page_key == "discharges" else
			[
				{"label": "Staffed capacity", "value": f"{int(selected_beds):,}", "help": "", "icon": ""},
				{"label": "Occupied beds", "value": f"{occupied_beds:,}", "help": "", "icon": ""},
				{"label": "Available beds", "value": f"{vacant_beds:,}", "help": "", "icon": ""},
			]
		)

	department_summary = build_department_summary(filtered, admissions, discharges, date_end, int(total_beds), departments_in_data)
	charts = {}
	daily = admissions.groupby(admissions["admission_date"].dt.date).size().rename_axis("Date").reset_index(name="Admissions")
	if not daily.empty:
		figure = px.line(daily, x="Date", y="Admissions", markers=True, title="Daily patient admissions", color_discrete_sequence=[COLORS["teal"]])
	else:
		figure = px.line(title="Daily patient admissions")
	charts["daily"] = apply_chart_style(figure).to_json()

	dept_counts = admissions.groupby("department").size().reset_index(name="Patients").sort_values("Patients", ascending=False)
	figure = px.bar(dept_counts, x="department", y="Patients", title="Department-wise patients", color="department", color_discrete_sequence=CHART_COLORS, text="Patients")
	figure.update_layout(showlegend=False)
	charts["departments"] = apply_chart_style(figure).to_json()

	monthly_admissions = admissions.assign(Month=admissions["admission_date"].dt.to_period("M").astype(str)).groupby("Month").size().reset_index(name="Admissions")
	monthly_discharges = discharges.assign(Month=discharges["discharge_date"].dt.to_period("M").astype(str)).groupby("Month").size().reset_index(name="Discharges")
	monthly = monthly_admissions.merge(monthly_discharges, on="Month", how="outer").fillna(0)
	monthly = monthly.melt(id_vars="Month", var_name="Activity", value_name="Patients")
	figure = px.bar(monthly, x="Month", y="Patients", color="Activity", barmode="group", title="Monthly admissions and discharges", color_discrete_map={"Admissions": COLORS["blue"], "Discharges": COLORS["teal"]}, text="Patients")
	charts["monthly"] = apply_chart_style(figure).to_json()

	department_distribution = admissions.groupby("department").size().reset_index(name="Patients")
	figure = px.pie(department_distribution, names="department", values="Patients", title="Patient distribution", color_discrete_sequence=CHART_COLORS, hole=0.52)
	charts["pie"] = apply_chart_style(figure).to_json()

	figure = go.Figure(data=[go.Pie(labels=["Occupied beds", "Available beds"], values=[occupied_beds, vacant_beds], hole=0.76, marker_colors=[COLORS["teal"], COLORS["light_blue"]], sort=False, textinfo="label+value")])
	figure.update_layout(title="Bed occupancy vs available beds", annotations=[dict(text=f"{occupancy_rate:.1f}%<br>occupied", x=0.5, y=0.5, showarrow=False, font=dict(size=18, color=COLORS["navy"]))])
	charts["beds"] = apply_chart_style(figure).to_json()

	comparison = department_summary.melt(id_vars="Department", value_vars=["Patients", "Admissions", "Discharges"], var_name="Measure", value_name="Count")
	figure = px.bar(comparison, x="Department", y="Count", color="Measure", barmode="group", text="Count", title="Department performance comparison", color_discrete_map={"Patients": COLORS["navy"], "Admissions": COLORS["teal"], "Discharges": COLORS["blue"]})
	charts["performance"] = apply_chart_style(figure).to_json()

	trend = discharges.copy()
	if not trend.empty:
		span_days = (date_end - date_start).days
		frequency = "D" if span_days <= 7 else "W-SUN" if span_days <= 90 else "M"
		trend_format = "%b %Y" if frequency == "M" else "%b %d"
		trend["period"] = trend["discharge_date"].dt.to_period(frequency).dt.start_time.dt.strftime(trend_format)
		trend = trend.groupby("period").agg(readmissions=("readmitted", "sum"), discharges=("patient_id", "size")).reset_index()
		trend["Readmission rate"] = (trend["readmissions"] / trend["discharges"] * 100).round(1)
	else:
		trend = pd.DataFrame(columns=["period", "readmissions", "discharges", "Readmission rate"])
	figure = px.area(trend, x="period", y="readmissions", title="Patient readmission trends", color_discrete_sequence=[COLORS["coral"]])
	charts["trends"] = apply_chart_style(figure).to_json()

	feedback = admissions.dropna(subset=["satisfaction"]).copy()
	feedback["positive"] = feedback["satisfaction"].ge(4).astype(int)
	satisfaction = feedback.groupby("department")["positive"].mean().mul(100).reset_index(name="Positive feedback (%)") if not feedback.empty else pd.DataFrame(columns=["department", "Positive feedback (%)"])
	figure = px.bar(satisfaction.sort_values("Positive feedback (%)"), x="Positive feedback (%)", y="department", orientation="h", title="Patient satisfaction by department", color_discrete_sequence=[COLORS["teal"]], text="Positive feedback (%)")
	charts["satisfaction"] = apply_chart_style(figure).to_json()

	daily_discharge_counts = discharges.groupby(discharges["discharge_date"].dt.date).size().rename_axis("Date").reset_index(name="Discharges")
	daily_flow = daily.merge(daily_discharge_counts, on="Date", how="outer").fillna(0).sort_values("Date")
	figure = go.Figure()
	figure.add_trace(go.Scatter(x=daily_flow["Date"], y=daily_flow["Admissions"], mode="lines+markers", name="Admissions", line=dict(color=COLORS["blue"], width=2), fill="tozeroy", fillcolor="rgba(90,169,214,0.18)"))
	figure.add_trace(go.Scatter(x=daily_flow["Date"], y=daily_flow["Discharges"], mode="lines+markers", name="Discharges", line=dict(color=COLORS["coral"], width=2)))
	figure.update_layout(title="Daily patient flow")
	charts["flow"] = apply_chart_style(figure).to_json()

	status_counts = patient_status(visible_records).value_counts().reindex(["Admitted", "Discharged", "Pending"], fill_value=0)
	status_figure = go.Figure(data=[go.Pie(labels=status_counts.index.tolist(), values=status_counts.tolist(), hole=0.28, marker_colors=[COLORS["teal"], COLORS["blue"], COLORS["coral"]], textinfo="label+value+percent")])
	status_figure.update_layout(title="Patient status")
	charts["status"] = apply_chart_style(status_figure).to_json()

	analytics_readmissions = discharges.groupby("department")["readmitted"].sum().reset_index(name="Readmissions")
	charts["readmission"] = apply_chart_style(px.bar(analytics_readmissions, x="department", y="Readmissions", title="Readmissions by department", color="department", color_discrete_sequence=CHART_COLORS)).to_json()
	charts["discharge"] = apply_chart_style(px.line(discharges.assign(Month=discharges["discharge_date"].dt.to_period("M").astype(str)).groupby("Month").size().reset_index(name="Discharges"), x="Month", y="Discharges", markers=True, title="Monthly discharges", color_discrete_sequence=[COLORS["coral"]])).to_json()

	bed_data = department_summary.copy()
	bed_data["Available beds"] = (bed_data["Bed capacity"] - bed_data["Occupied beds"]).clip(lower=0)
	figure = go.Figure()
	figure.add_bar(name="Occupied", x=bed_data["Department"], y=bed_data["Occupied beds"], marker_color=COLORS["teal"])
	figure.add_bar(name="Available", x=bed_data["Department"], y=bed_data["Available beds"], marker_color=COLORS["light_blue"])
	figure.update_layout(barmode="stack", title="Bed allocation by department")
	charts["bed-stack"] = apply_chart_style(figure).to_json()

	dept_admissions = admissions.groupby("department").size().reset_index(name="Admissions")
	figure = px.bar(dept_admissions.sort_values("Admissions"), x="Admissions", y="department", orientation="h", title="Admissions by department", color="department", color_discrete_sequence=CHART_COLORS)
	charts["dept-admissions"] = apply_chart_style(figure).to_json()
	dept_occupied = filtered[
		filtered["admission_date"].dt.normalize().le(pd.Timestamp(date_end))
		& (filtered["discharge_date"].isna() | filtered["discharge_date"].dt.normalize().gt(pd.Timestamp(date_end)))
	].groupby("department")["patient_id"].nunique().reset_index(name="Occupied beds")
	figure = px.bar(dept_occupied.sort_values("Occupied beds"), x="Occupied beds", y="department", orientation="h", title="Occupied beds by department", color="department", color_discrete_sequence=CHART_COLORS)
	charts["dept-occupied"] = apply_chart_style(figure).to_json()

	recent_admissions = patient_table(admissions.sort_values("admission_date", ascending=False).head(5))
	recent_discharges = patient_table(discharges.sort_values("discharge_date", ascending=False).head(5))
	department_department_table = department_summary[["Department", "Patients", "Admissions", "Discharges", "Occupancy"]]
	bed_summary = department_summary[["Department", "Occupied beds", "Bed capacity"]].copy()
	bed_summary["Available beds"] = (bed_summary["Bed capacity"] - bed_summary["Occupied beds"]).clip(lower=0)

	kpi_report = pd.DataFrame([
		{"Indicator": "Total Patients", "Value": patient_count, "Calculation": "Unique patients admitted in selected period"},
		{"Indicator": "Total Admissions", "Value": admission_count, "Calculation": "Admissions with admission date in selected period"},
		{"Indicator": "Total Discharges", "Value": discharge_count, "Calculation": "Discharges with discharge date in selected period"},
		{"Indicator": "Available Beds", "Value": vacant_beds, "Calculation": "Staffed capacity minus occupied beds at period end"},
		{"Indicator": "Bed Occupancy Rate", "Value": round(occupancy_rate, 1), "Calculation": "Occupied beds / staffed capacity x 100"},
		{"Indicator": "Readmission Rate", "Value": round(readmission_rate, 1), "Calculation": "Readmitted discharges / total discharges x 100"},
		{"Indicator": "Average Length of Stay", "Value": round(average_stay, 1), "Calculation": "Stay days for discharged patients / discharges"},
		{"Indicator": "Patient Satisfaction", "Value": round(satisfaction_rate, 1), "Calculation": "Feedback scores >= 4 / all feedback scores x 100"},
		{"Indicator": "Admission Rate", "Value": round(admission_rate, 1), "Calculation": "Total admissions / unique patients x 100"},
	])

	department_tabs = []
	for _, row in department_summary.iterrows():
		department_tabs.append({
			"name": row["Department"], "patients": f"{int(row['Patients']):,}",
			"admissions": f"{int(row['Admissions']):,}", "discharges": f"{int(row['Discharges']):,}",
			"occupancy": row["Occupancy"],
		})

	dashboard_admission_trend = admissions.sort_values("admission_date")
	dashboard_admission_trend = dashboard_admission_trend.groupby(
		dashboard_admission_trend["admission_date"].dt.to_period("M").astype(str)
	).size().reset_index(name="Patients")
	dashboard_admission_trend.columns = ["Month", "Patients"]
	admission_trend_figure = px.line(
		dashboard_admission_trend,
		x="Month",
		y="Patients",
		title="Patient Admission Trends",
		markers=True,
		color_discrete_sequence=[COLORS["teal"]],
	)
	admission_trend_figure.update_traces(
		line=dict(width=3),
		hovertemplate="<b>%{x}</b><br>Patients: %{y}<extra></extra>",
	)
	charts["dashboard-admissions"] = apply_compact_chart_style(admission_trend_figure, height=280).to_json()

	dashboard_patient_records = admissions.sort_values(
		"admission_date", ascending=False
	).drop_duplicates("patient_id", keep="first")
	dashboard_department_distribution = dashboard_patient_records.groupby("department").size().reset_index(name="Patients")
	department_pie_figure = px.pie(
		dashboard_department_distribution,
		names="department",
		values="Patients",
		title="Department-wise Patient Distribution",
		hole=0.45,
		color_discrete_sequence=CHART_COLORS,
	)
	department_pie_figure.update_traces(
		textinfo="percent",
		textposition="inside",
		hovertemplate="<b>%{label}</b><br>Patients: %{value}<br>Share: %{percent}<extra></extra>",
	)
	apply_compact_chart_style(department_pie_figure, height=280)
	department_pie_figure.update_layout(legend=dict(
		orientation="v", yanchor="middle", y=0.5, xanchor="right", x=1,
		font=dict(size=9), bgcolor="rgba(255,255,255,0)",
	))
	charts["dashboard-department-pie"] = department_pie_figure.to_json()

	dashboard_monthly = admissions.assign(
		Month=admissions["admission_date"].dt.to_period("M").astype(str)
	).groupby("Month")["patient_id"].nunique().reset_index(name="Patients")
	monthly_figure = px.bar(
		dashboard_monthly,
		x="Month",
		y="Patients",
		title="Monthly Patient Statistics",
		color_discrete_sequence=[COLORS["teal"]],
		text="Patients",
	)
	monthly_figure.update_traces(
		textposition="outside",
		hovertemplate="<b>%{x}</b><br>Patients: %{y}<extra></extra>",
	)
	charts["dashboard-monthly"] = apply_compact_chart_style(monthly_figure, height=280).to_json()

	recent_records = patient_table(
		dashboard_patient_records.head(8)
	)
	recent_patient_table = (
		recent_records[["Patient ID", "Patient Name", "Department", "Admission Date", "Patient Status"]]
		.rename(columns={"Patient Name": "Name"})
		.to_html(index=False, classes="recent-patient-table", border=0, escape=True)
		if not recent_records.empty else ""
	)

	table_html = ""
	if page_key in {"admissions", "discharges", "patients"}:
		source = admissions if page_key == "admissions" else discharges if page_key == "discharges" else visible_records
		table_html = dataframe_html(patient_table(source)) if not source.empty else ""

	visible_charts = (
		{key: charts[key] for key in (
			"dashboard-admissions", "dashboard-department-pie", "dashboard-monthly"
		)}
		if page_key == "dashboard" else charts
	)

	return {
		"page_key": page_key, "page_title": NAVIGATION[page_key][0], "today": today,
		"data_source": data_source, "date_start": date_start, "date_end": date_end,
		"min_event_date": min_event_date, "max_event_date": max_event_date,
		"departments_in_data": departments_in_data, "department_filter": department_filter,
		"gender_options": gender_options, "gender_filter": gender_filter, "search_query": search_query,
		"total_beds": total_beds, "period": period, "period_options": period_options,
		"kpis": kpis, "occupancy_rate": occupancy_rate,
		"dashboard_kpis": kpis if page_key == "dashboard" else [],
		"recent_patient_table": recent_patient_table if page_key == "dashboard" else "",
		"bed_occupancy": None if page_key == "dashboard" else min(max(occupancy_rate, 0), 100),
		"occupied_beds": dashboard_occupied_beds if page_key == "dashboard" else occupied_beds,
		"vacant_beds": None if page_key == "dashboard" else vacant_beds,
		"admissions_table": dataframe_html(recent_admissions),
		"discharges_table": dataframe_html(recent_discharges),
		"department_table": dataframe_html(department_department_table),
		"bed_table": dataframe_html(bed_summary),
		"bed_department_table": dataframe_html(department_summary[["Department", "Occupied beds", "Bed capacity", "Occupancy"]]),
		"status_counts": [{"label": label, "value": f"{int(status_counts[label]):,}"} for label in status_counts.index],
		"table_html": table_html, "kpi_table": dataframe_html(kpi_report),
		"department_full_table": dataframe_html(department_summary),
		"department_tabs": department_tabs, "charts": visible_charts,
		"records_count": len(records), "departments_count": records["department"].nunique(),
		"kpi_report": kpi_report, "department_summary": department_summary,
		"admissions": admissions, "discharges": discharges, "visible_records": visible_records,
		"filtered": filtered, "flash_message": None,
	}


@app.context_processor
def inject_request():
	return {"request": request}


@app.route("/")
@app.route("/dashboard")
def dashboard():
	context = get_patient_analytics_context("dashboard")
	messages = get_flashed_messages()
	context["flash_message"] = messages[-1] if messages else None
	return render_template("temp.html", **context)


def render_patient_analytics_page(page_key: str):
	context = get_patient_analytics_context(page_key)
	messages = get_flashed_messages()
	context["flash_message"] = messages[-1] if messages else None
	return render_template("temp.html", **context)


@app.route("/demographics")
def patient_demographics():
	return render_patient_analytics_page("demographics")


@app.route("/disease-treatment")
def disease_treatment():
	return render_patient_analytics_page("disease-treatment")


@app.route("/financial-analysis")
def financial_analysis():
	return render_patient_analytics_page("financial")


@app.route("/outcomes")
def outcome_analysis():
	return render_patient_analytics_page("outcomes")


@app.route("/satisfaction")
def satisfaction_analysis():
	return render_patient_analytics_page("satisfaction")


@app.route("/patient-records")
def patient_records():
	return render_patient_analytics_page("patient-records")


@app.route("/patients")
def patients():
	return redirect(url_for("patient_records"))


@app.route("/admissions")
def admissions():
	return redirect(url_for("dashboard"))


@app.route("/discharges")
def discharges():
	return redirect(url_for("dashboard"))


@app.route("/beds")
def beds():
	return redirect(url_for("dashboard"))


@app.route("/departments")
def departments():
	return redirect(url_for("disease_treatment"))


@app.route("/analytics")
def analytics():
	return redirect(url_for("disease_treatment"))


@app.route("/reports")
def reports():
	return redirect(url_for("financial_analysis"))


@app.route("/upload", methods=["GET", "POST"])
def upload():
	if request.method == "GET":
		return redirect(url_for("dashboard"))
	uploaded_file = request.files.get("uploaded_file")
	if uploaded_file is None or uploaded_file.filename == "":
		flash("Upload could not be imported: no file was selected.")
	else:
		try:
			imported = normalize_upload(uploaded_file)
			added_count = append_import(imported)
			flash(f"Added {added_count:,} de-identified records. Existing records were preserved.")
		except Exception as error:
			flash(f"Upload could not be imported: {error}")
	return redirect(url_for("dashboard"))


@app.route("/settings")
def settings():
	return redirect(url_for("dashboard"))


@app.route("/settings/reset-synthetic", methods=["POST"])
def reset_synthetic():
	records, data_source = load_records()
	if data_source == "Synthetic demonstration data":
		save_records(create_synthetic_data(), "Synthetic demonstration data")
	return redirect(url_for("settings"))


@app.route("/download/<kind>/<format>")
def download_report(kind: str, format: str):
	if kind == "patient-records":
		records = load_patient_analytics_dataset()
		filtered, _ = filter_patient_analytics_records(records, request.args)
		frame = filtered.rename(columns=PATIENT_DISPLAY_COLUMNS).loc[
			:, list(PATIENT_DISPLAY_COLUMNS.values())
		]
	else:
		context_page = "reports" if kind == "kpi" else kind if kind in NAVIGATION else "dashboard"
		context = get_dashboard_context(context_page)
		if kind == "kpi":
			frame = context["kpi_report"]
		elif kind == "departments":
			frame = context["department_summary"]
		elif kind == "admissions":
			frame = patient_table(context["admissions"])
		elif kind == "discharges":
			frame = patient_table(context["discharges"])
		else:
			frame = patient_table(context["visible_records"])
	if format == "xlsx":
		payload = excel_bytes(frame, "Report")
		return Response(
			payload,
			mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
			headers={"Content-Disposition": f"attachment; filename={kind}_report.xlsx"},
		)
	return Response(
		frame.to_csv(index=False).encode("utf-8"),
		mimetype="text/csv",
		headers={"Content-Disposition": f"attachment; filename={kind}_report.csv"},
	)


if __name__ == "__main__":
	app.run(debug=True)
