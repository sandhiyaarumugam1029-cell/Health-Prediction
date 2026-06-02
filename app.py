from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import re
import os
from datetime import datetime
from dotenv import load_dotenv
from google import genai

load_dotenv()

app = Flask(__name__)
app.secret_key = "health_prediction_secret"

DATABASE = "patients.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            dob TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            glucose REAL NOT NULL,
            haemoglobin REAL NOT NULL,
            cholesterol REAL NOT NULL,
            remarks TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def validate_email(email):
    return re.match(r"^[\w\.-]+@[\w\.-]+\.com$", email)


def validate_form(full_name, dob, email, glucose, haemoglobin, cholesterol):
    if not full_name.strip():
        return "Full name is required."

    if not validate_email(email):
        return "Email must be valid and end with .com"

    try:
        dob_date = datetime.strptime(dob, "%Y-%m-%d").date()
        today = datetime.today().date()

        if dob_date > today:
            return "Date of birth cannot be a future date."

    except ValueError:
        return "Invalid date format."

    try:
        glucose_value = float(glucose)
        haemoglobin_value = float(haemoglobin)
        cholesterol_value = float(cholesterol)

        if glucose_value < 0 or haemoglobin_value < 0 or cholesterol_value < 0:
            return "Blood test values cannot be negative."

    except ValueError:
        return "Blood test values must be numeric."

    return None


def ai_health_prediction(glucose, haemoglobin, cholesterol):
    api_key = os.getenv("GEMINI_API_KEY")

    if api_key:
        try:
            client = genai.Client(api_key=api_key)

            prompt = f"""
            Analyze these blood test values and predict possible health risks.

            Glucose: {glucose}
            Haemoglobin: {haemoglobin}
            Cholesterol: {cholesterol}

            Give result in 1 or 2 short sentences.
            Mention possible disease risks only.
            Do not give medicine names.
            End with: Consult a doctor for confirmation.
            """

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )

            return response.text.strip()

        except Exception as e:
            print("Gemini API Error:", e)

    glucose = float(glucose)
    haemoglobin = float(haemoglobin)
    cholesterol = float(cholesterol)

    risks = []

    if glucose >= 126:
        risks.append("High diabetes risk")
    elif glucose >= 100:
        risks.append("Pre-diabetes risk")

    if haemoglobin < 12:
        risks.append("Possible anaemia risk")
    elif haemoglobin > 17:
        risks.append("High haemoglobin level risk")

    if cholesterol >= 240:
        risks.append("High cholesterol risk")
    elif cholesterol >= 200:
        risks.append("Borderline cholesterol risk")

    if risks:
        return ", ".join(risks) + ". Consult a doctor for confirmation."

    return "Blood values appear mostly normal. Consult a doctor for confirmation."


@app.route("/")
def index():
    search = request.args.get("search", "")

    conn = get_db()

    if search:
        patients = conn.execute("""
            SELECT * FROM patients
            WHERE full_name LIKE ? OR email LIKE ?
            ORDER BY id DESC
        """, (f"%{search}%", f"%{search}%")).fetchall()
    else:
        patients = conn.execute("SELECT * FROM patients ORDER BY id DESC").fetchall()

    conn.close()

    return render_template("index.html", patients=patients, search=search)


@app.route("/add", methods=["GET", "POST"])
def add_patient():
    if request.method == "POST":
        full_name = request.form["full_name"]
        dob = request.form["dob"]
        email = request.form["email"]
        glucose = request.form["glucose"]
        haemoglobin = request.form["haemoglobin"]
        cholesterol = request.form["cholesterol"]

        error = validate_form(full_name, dob, email, glucose, haemoglobin, cholesterol)

        if error:
            flash(error, "danger")
            return redirect(url_for("add_patient"))

        remarks = ai_health_prediction(glucose, haemoglobin, cholesterol)

        conn = get_db()

        existing_patient = conn.execute(
            "SELECT * FROM patients WHERE email = ?",
            (email,)
        ).fetchone()

        if existing_patient:
            conn.execute("""
                UPDATE patients
                SET full_name = ?, dob = ?, glucose = ?,
                    haemoglobin = ?, cholesterol = ?, remarks = ?
                WHERE email = ?
            """, (
                full_name,
                dob,
                float(glucose),
                float(haemoglobin),
                float(cholesterol),
                remarks,
                email
            ))

            flash("Same email found. Previous record updated successfully.", "success")

        else:
            conn.execute("""
                INSERT INTO patients
                (full_name, dob, email, glucose, haemoglobin, cholesterol, remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                full_name,
                dob,
                email,
                float(glucose),
                float(haemoglobin),
                float(cholesterol),
                remarks
            ))

            flash("Patient record added successfully.", "success")

        conn.commit()
        conn.close()

        return redirect(url_for("index"))

    return render_template("add.html")


@app.route("/edit/<int:id>", methods=["GET", "POST"])
def edit_patient(id):
    conn = get_db()
    patient = conn.execute("SELECT * FROM patients WHERE id = ?", (id,)).fetchone()

    if patient is None:
        conn.close()
        flash("Patient record not found.", "danger")
        return redirect(url_for("index"))

    if request.method == "POST":
        full_name = request.form["full_name"]
        dob = request.form["dob"]
        email = request.form["email"]
        glucose = request.form["glucose"]
        haemoglobin = request.form["haemoglobin"]
        cholesterol = request.form["cholesterol"]

        error = validate_form(full_name, dob, email, glucose, haemoglobin, cholesterol)

        if error:
            conn.close()
            flash(error, "danger")
            return redirect(url_for("edit_patient", id=id))

        duplicate = conn.execute(
            "SELECT * FROM patients WHERE email = ? AND id != ?",
            (email, id)
        ).fetchone()

        if duplicate:
            conn.close()
            flash("This email already exists for another patient.", "danger")
            return redirect(url_for("edit_patient", id=id))

        remarks = ai_health_prediction(glucose, haemoglobin, cholesterol)

        conn.execute("""
            UPDATE patients
            SET full_name = ?, dob = ?, email = ?, glucose = ?,
                haemoglobin = ?, cholesterol = ?, remarks = ?
            WHERE id = ?
        """, (
            full_name,
            dob,
            email,
            float(glucose),
            float(haemoglobin),
            float(cholesterol),
            remarks,
            id
        ))

        conn.commit()
        conn.close()

        flash("Patient record updated successfully.", "success")
        return redirect(url_for("index"))

    conn.close()
    return render_template("edit.html", patient=patient)


@app.route("/delete/<int:id>")
def delete_patient(id):
    conn = get_db()
    conn.execute("DELETE FROM patients WHERE id = ?", (id,))
    conn.commit()
    conn.close()

    flash("Patient record deleted successfully.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)