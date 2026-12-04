import os
import csv
import io
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "resq.db")
app = Flask(__name__)
app.secret_key = os.environ.get("RESQ_SECRET_KEY", "change-this-secret-key-before-deployment")

SEVERITY_POINTS = {"Critical": 100, "High": 75, "Medium": 50, "Low": 25}
RESOURCE_TYPES = ["Food packets", "Drinking water (litres)", "First-aid kits", "Medicine kits", "Blankets", "Rescue boats"]

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'admin'
    );
    CREATE TABLE IF NOT EXISTS disaster_areas (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, district TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'Tamil Nadu', risk_level TEXT NOT NULL DEFAULT 'Medium',
        latitude REAL, longitude REAL, notes TEXT
    );
    CREATE TABLE IF NOT EXISTS incidents (
        id INTEGER PRIMARY KEY AUTOINCREMENT, reporter TEXT NOT NULL, phone TEXT,
        disaster_type TEXT NOT NULL, area_id INTEGER, location TEXT NOT NULL,
        description TEXT NOT NULL, people_affected INTEGER NOT NULL DEFAULT 1,
        people_trapped INTEGER NOT NULL DEFAULT 0, severity TEXT NOT NULL,
        priority_score INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Reported',
        created_at TEXT NOT NULL, FOREIGN KEY(area_id) REFERENCES disaster_areas(id)
    );
    CREATE TABLE IF NOT EXISTS rescue_teams (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, team_type TEXT NOT NULL,
        members INTEGER NOT NULL DEFAULT 1, phone TEXT, base_location TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Available'
    );
    CREATE TABLE IF NOT EXISTS shelters (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, location TEXT NOT NULL,
        capacity INTEGER NOT NULL, occupied INTEGER NOT NULL DEFAULT 0, contact TEXT,
        status TEXT NOT NULL DEFAULT 'Open'
    );
    CREATE TABLE IF NOT EXISTS resources (
        id INTEGER PRIMARY KEY AUTOINCREMENT, resource_type TEXT NOT NULL UNIQUE,
        quantity INTEGER NOT NULL DEFAULT 0, unit TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS allocations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id INTEGER NOT NULL,
        resource_id INTEGER NOT NULL, quantity INTEGER NOT NULL, allocated_at TEXT NOT NULL,
        notes TEXT, FOREIGN KEY(incident_id) REFERENCES incidents(id),
        FOREIGN KEY(resource_id) REFERENCES resources(id)
    );
    CREATE TABLE IF NOT EXISTS operations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id INTEGER NOT NULL,
        team_id INTEGER, action TEXT NOT NULL, notes TEXT, created_at TEXT NOT NULL,
        FOREIGN KEY(incident_id) REFERENCES incidents(id), FOREIGN KEY(team_id) REFERENCES rescue_teams(id)
    );
    """)
    if not conn.execute("SELECT id FROM users WHERE username='admin'").fetchone():
        conn.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                     ("admin", generate_password_hash("ResQ@123"), "admin"))
    if conn.execute("SELECT COUNT(*) n FROM resources").fetchone()["n"] == 0:
        seeds = [
            ("Food packets", 1200, "packets"), ("Drinking water (litres)", 5000, "litres"),
            ("First-aid kits", 150, "kits"), ("Medicine kits", 200, "kits"),
            ("Blankets", 600, "pieces"), ("Rescue boats", 8, "boats")
        ]
        conn.executemany("INSERT INTO resources(resource_type,quantity,unit) VALUES(?,?,?)", seeds)
    if conn.execute("SELECT COUNT(*) n FROM disaster_areas").fetchone()["n"] == 0:
        conn.executemany("""INSERT INTO disaster_areas(name,district,state,risk_level,latitude,longitude,notes)
        VALUES(?,?,?,?,?,?,?)""", [
            ("Adyar River Zone", "Chennai", "Tamil Nadu", "High", 13.0067, 80.2570, "Flood-prone river bank"),
            ("Velachery Low-lying Area", "Chennai", "Tamil Nadu", "High", 12.9750, 80.2200, "Waterlogging risk"),
            ("Nagapattinam Coast", "Nagapattinam", "Tamil Nadu", "Critical", 10.7672, 79.8449, "Coastal cyclone exposure")
        ])
    if conn.execute("SELECT COUNT(*) n FROM rescue_teams").fetchone()["n"] == 0:
        conn.executemany("""INSERT INTO rescue_teams(name,team_type,members,phone,base_location,status)
        VALUES(?,?,?,?,?,?)""", [
            ("Coastal Rescue Unit", "Boat rescue", 8, "9000000001", "Nagapattinam", "Available"),
            ("City Medical Team", "Medical", 5, "9000000002", "Chennai", "Available"),
            ("Rapid Response Team", "Search and rescue", 10, "9000000003", "Chennai", "Available")
        ])
    if conn.execute("SELECT COUNT(*) n FROM shelters").fetchone()["n"] == 0:
        conn.executemany("""INSERT INTO shelters(name,location,capacity,occupied,contact,status)
        VALUES(?,?,?,?,?,?)""", [
            ("Government Relief School", "Velachery, Chennai", 250, 45, "044-20000001", "Open"),
            ("Community Cyclone Shelter", "Nagapattinam", 400, 110, "04365-200001", "Open"),
            ("Adyar Community Hall", "Adyar, Chennai", 150, 20, "044-20000002", "Open")
        ])
    conn.commit()
    conn.close()

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to access the control panel.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def priority_score(severity, affected, trapped):
    # Severity is the dominant factor; people trapped and affected add urgency.
    return min(100, SEVERITY_POINTS.get(severity, 25) + min(trapped, 20) + min(affected // 10, 15))

@app.context_processor
def inject_globals():
    return {"current_user": session.get("username"), "resource_types": RESOURCE_TYPES}

@app.route("/")
def home():
    conn = db()
    stats = {
        "incidents": conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0],
        "critical": conn.execute("SELECT COUNT(*) FROM incidents WHERE severity='Critical' AND status!='Resolved'").fetchone()[0],
        "teams": conn.execute("SELECT COUNT(*) FROM rescue_teams WHERE status='Available'").fetchone()[0],
        "resources": conn.execute("SELECT COALESCE(SUM(quantity),0) FROM resources").fetchone()[0],
        "shelters": conn.execute("SELECT COUNT(*) FROM shelters WHERE status='Open'").fetchone()[0]
    }
    latest = conn.execute("""SELECT i.*, a.name area_name FROM incidents i
        LEFT JOIN disaster_areas a ON a.id=i.area_id ORDER BY i.priority_score DESC, i.created_at DESC LIMIT 6""").fetchall()
    conn.close()
    return render_template("dashboard.html", stats=stats, latest=latest)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = db()
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"], session["username"], session["role"] = user["id"], user["username"], user["role"]
            flash("Welcome to the ResQ control panel.", "success")
            return redirect(url_for("home"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))

@app.route("/report", methods=["GET", "POST"])
def report_incident():
    conn = db()
    areas = conn.execute("SELECT * FROM disaster_areas ORDER BY district,name").fetchall()
    if request.method == "POST":
        reporter = request.form.get("reporter", "").strip()
        disaster_type = request.form.get("disaster_type", "")
        location = request.form.get("location", "").strip()
        description = request.form.get("description", "").strip()
        try:
            affected = max(1, int(request.form.get("people_affected", 1)))
            trapped = max(0, int(request.form.get("people_trapped", 0)))
            area_id = int(request.form.get("area_id") or 0) or None
        except ValueError:
            flash("Please enter valid numbers.", "danger")
            return render_template("report.html", areas=areas)
        severity = request.form.get("severity", "Medium")
        if not reporter or not location or not description or disaster_type not in ["Flood", "Cyclone", "Earthquake", "Fire", "Landslide", "Other"] or severity not in SEVERITY_POINTS:
            flash("Please complete all required fields.", "danger")
        else:
            score = priority_score(severity, affected, trapped)
            cur = conn.execute("""INSERT INTO incidents(reporter,phone,disaster_type,area_id,location,description,
                people_affected,people_trapped,severity,priority_score,status,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (reporter, request.form.get("phone","").strip(), disaster_type, area_id, location, description,
                 affected, trapped, severity, score, "Reported", datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            incident_id = cur.lastrowid
            conn.execute("INSERT INTO operations(incident_id,action,notes,created_at) VALUES(?,?,?,?)",
                         (incident_id, "Incident reported", "Initial report submitted through public form.", datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            conn.close()
            flash(f"Incident #{incident_id} submitted. Reference number saved.", "success")
            return redirect(url_for("report_incident"))
    conn.close()
    return render_template("report.html", areas=areas)

@app.route("/incidents")
@login_required
def incidents():
    conn = db()
    rows = conn.execute("""SELECT i.*,a.name area_name FROM incidents i LEFT JOIN disaster_areas a ON a.id=i.area_id
        ORDER BY CASE i.severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
        i.priority_score DESC, i.created_at DESC""").fetchall()
    conn.close()
    return render_template("incidents.html", incidents=rows)

@app.route("/incident/<int:incident_id>", methods=["GET", "POST"])
@login_required
def incident_detail(incident_id):
    conn = db()
    incident = conn.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if not incident:
        conn.close()
        abort(404)
    if request.method == "POST":
        status = request.form.get("status")
        if status not in ["Reported", "Verified", "Dispatched", "In Progress", "Resolved"]:
            flash("Invalid status.", "danger")
        else:
            conn.execute("UPDATE incidents SET status=? WHERE id=?", (status, incident_id))
            conn.execute("INSERT INTO operations(incident_id,action,notes,created_at) VALUES(?,?,?,?)",
                         (incident_id, "Status changed to " + status, request.form.get("notes","").strip(), datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            flash("Incident status updated.", "success")
        conn.close()
        return redirect(url_for("incident_detail", incident_id=incident_id))
    history = conn.execute("""SELECT o.*,t.name team_name FROM operations o LEFT JOIN rescue_teams t ON t.id=o.team_id
        WHERE o.incident_id=? ORDER BY o.id DESC""", (incident_id,)).fetchall()
    allocations = conn.execute("""SELECT a.*,r.resource_type,r.unit FROM allocations a JOIN resources r ON r.id=a.resource_id
        WHERE a.incident_id=? ORDER BY a.id DESC""", (incident_id,)).fetchall()
    conn.close()
    return render_template("incident_detail.html", incident=incident, history=history, allocations=allocations)

@app.route("/areas", methods=["GET", "POST"])
@login_required
def areas():
    conn = db()
    if request.method == "POST":
        try:
            conn.execute("""INSERT INTO disaster_areas(name,district,state,risk_level,latitude,longitude,notes)
                VALUES(?,?,?,?,?,?,?)""", (request.form["name"].strip(), request.form["district"].strip(),
                request.form.get("state","Tamil Nadu").strip(), request.form.get("risk_level","Medium"),
                float(request.form["latitude"]) if request.form.get("latitude") else None,
                float(request.form["longitude"]) if request.form.get("longitude") else None,
                request.form.get("notes","").strip()))
            conn.commit()
            flash("Disaster-prone area registered.", "success")
        except (ValueError, KeyError):
            flash("Please provide valid area details.", "danger")
        conn.close()
        return redirect(url_for("areas"))
    rows = conn.execute("SELECT * FROM disaster_areas ORDER BY district,name").fetchall()
    conn.close()
    return render_template("areas.html", areas=rows)

@app.route("/teams", methods=["GET", "POST"])
@login_required
def teams():
    conn = db()
    if request.method == "POST":
        try:
            conn.execute("""INSERT INTO rescue_teams(name,team_type,members,phone,base_location,status)
                VALUES(?,?,?,?,?,?)""", (request.form["name"].strip(), request.form["team_type"].strip(),
                int(request.form["members"]), request.form.get("phone","").strip(),
                request.form["base_location"].strip(), request.form.get("status","Available")))
            conn.commit()
            flash("Rescue team registered.", "success")
        except (ValueError, KeyError):
            flash("Please enter valid team details.", "danger")
        conn.close()
        return redirect(url_for("teams"))
    rows = conn.execute("SELECT * FROM rescue_teams ORDER BY status,name").fetchall()
    conn.close()
    return render_template("teams.html", teams=rows)

@app.route("/shelters", methods=["GET", "POST"])
@login_required
def shelters():
    conn = db()
    if request.method == "POST":
        try:
            capacity = int(request.form["capacity"])
            occupied = int(request.form.get("occupied", 0))
            if capacity < 1 or occupied < 0 or occupied > capacity:
                raise ValueError()
            conn.execute("""INSERT INTO shelters(name,location,capacity,occupied,contact,status)
                VALUES(?,?,?,?,?,?)""", (request.form["name"].strip(), request.form["location"].strip(),
                capacity, occupied, request.form.get("contact","").strip(), request.form.get("status","Open")))
            conn.commit()
            flash("Shelter added.", "success")
        except (ValueError, KeyError):
            flash("Check capacity and occupied-bed values.", "danger")
        conn.close()
        return redirect(url_for("shelters"))
    rows = conn.execute("SELECT * FROM shelters ORDER BY status,name").fetchall()
    conn.close()
    return render_template("shelters.html", shelters=rows)

@app.route("/resources", methods=["GET", "POST"])
@login_required
def resources():
    conn = db()
    if request.method == "POST":
        try:
            resource_id = int(request.form["resource_id"])
            change = int(request.form["quantity"])
            current = conn.execute("SELECT quantity FROM resources WHERE id=?", (resource_id,)).fetchone()
            if not current or current["quantity"] + change < 0:
                raise ValueError()
            conn.execute("UPDATE resources SET quantity=quantity+? WHERE id=?", (change, resource_id))
            conn.commit()
            flash("Inventory updated.", "success")
        except (ValueError, KeyError):
            flash("Invalid update. Stock cannot become negative.", "danger")
        conn.close()
        return redirect(url_for("resources"))
    rows = conn.execute("SELECT * FROM resources ORDER BY resource_type").fetchall()
    conn.close()
    return render_template("resources.html", resources=rows)

@app.route("/allocate", methods=["GET", "POST"])
@login_required
def allocate():
    conn = db()
    if request.method == "POST":
        try:
            incident_id = int(request.form["incident_id"])
            resource_id = int(request.form["resource_id"])
            quantity = int(request.form["quantity"])
            resource = conn.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
            incident = conn.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
            if not resource or not incident or quantity <= 0 or quantity > resource["quantity"]:
                raise ValueError()
            conn.execute("UPDATE resources SET quantity=quantity-? WHERE id=?", (quantity, resource_id))
            conn.execute("INSERT INTO allocations(incident_id,resource_id,quantity,allocated_at,notes) VALUES(?,?,?,?,?)",
                         (incident_id, resource_id, quantity, datetime.now().strftime("%Y-%m-%d %H:%M"), request.form.get("notes","").strip()))
            conn.execute("INSERT INTO operations(incident_id,action,notes,created_at) VALUES(?,?,?,?)",
                         (incident_id, "Resource allocated", f"{quantity} {resource['unit']} of {resource['resource_type']}. " + request.form.get("notes","").strip(), datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            flash("Resource allocation recorded and stock reduced.", "success")
        except (ValueError, KeyError):
            flash("Allocation failed. Check incident, resource and available quantity.", "danger")
        conn.close()
        return redirect(url_for("allocate"))
    incidents_rows = conn.execute("SELECT id,location,disaster_type,severity,status FROM incidents WHERE status!='Resolved' ORDER BY priority_score DESC").fetchall()
    resources_rows = conn.execute("SELECT * FROM resources ORDER BY resource_type").fetchall()
    teams_rows = conn.execute("SELECT * FROM rescue_teams WHERE status='Available' ORDER BY name").fetchall()
    conn.close()
    return render_template("allocate.html", incidents=incidents_rows, resources=resources_rows, teams=teams_rows)

@app.route("/dispatch-team", methods=["POST"])
@login_required
def dispatch_team():
    try:
        incident_id = int(request.form["incident_id"])
        team_id = int(request.form["team_id"])
    except (ValueError, KeyError):
        flash("Select a valid incident and team.", "danger")
        return redirect(url_for("allocate"))
    conn = db()
    incident = conn.execute("SELECT id FROM incidents WHERE id=?", (incident_id,)).fetchone()
    team = conn.execute("SELECT * FROM rescue_teams WHERE id=?", (team_id,)).fetchone()
    if not incident or not team or team["status"] != "Available":
        flash("Team is not available or selection is invalid.", "danger")
    else:
        conn.execute("UPDATE rescue_teams SET status='Deployed' WHERE id=?", (team_id,))
        conn.execute("UPDATE incidents SET status='Dispatched' WHERE id=?", (incident_id,))
        conn.execute("INSERT INTO operations(incident_id,team_id,action,notes,created_at) VALUES(?,?,?,?,?)",
                     (incident_id, team_id, "Rescue team dispatched", team["name"] + " dispatched to incident.", datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        flash("Rescue team dispatched and marked as deployed.", "success")
    conn.close()
    return redirect(url_for("allocate"))

@app.route("/team/<int:team_id>/release", methods=["POST"])
@login_required
def release_team(team_id):
    conn = db()
    conn.execute("UPDATE rescue_teams SET status='Available' WHERE id=?", (team_id,))
    conn.commit()
    conn.close()
    flash("Team marked available.", "success")
    return redirect(url_for("teams"))

@app.route("/history")
@login_required
def history():
    conn = db()
    rows = conn.execute("""SELECT o.*,i.location,i.disaster_type,t.name team_name
        FROM operations o JOIN incidents i ON i.id=o.incident_id
        LEFT JOIN rescue_teams t ON t.id=o.team_id ORDER BY o.id DESC LIMIT 250""").fetchall()
    conn.close()
    return render_template("history.html", history=rows)

@app.route("/reports")
@login_required
def reports():
    conn = db()
    summary = conn.execute("""SELECT COUNT(*) total,
        SUM(CASE WHEN status='Resolved' THEN 1 ELSE 0 END) resolved,
        SUM(CASE WHEN severity='Critical' THEN 1 ELSE 0 END) critical,
        SUM(CASE WHEN status!='Resolved' THEN 1 ELSE 0 END) active FROM incidents""").fetchone()
    by_type = conn.execute("SELECT disaster_type,COUNT(*) count FROM incidents GROUP BY disaster_type ORDER BY count DESC").fetchall()
    by_status = conn.execute("SELECT status,COUNT(*) count FROM incidents GROUP BY status").fetchall()
    conn.close()
    return render_template("reports.html", summary=summary, by_type=by_type, by_status=by_status)

@app.route("/reports.csv")
@login_required
def reports_csv():
    conn = db()
    rows = conn.execute("""SELECT i.id,i.reporter,i.phone,i.disaster_type,i.location,i.description,
        i.people_affected,i.people_trapped,i.severity,i.priority_score,i.status,i.created_at
        FROM incidents i ORDER BY i.created_at DESC""").fetchall()
    conn.close()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Incident ID","Reporter","Phone","Disaster Type","Location","Description","People Affected","People Trapped","Severity","Priority Score","Status","Reported At"])
    writer.writerows([tuple(r) for r in rows])
    mem = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    mem.seek(0)
    return send_file(mem, mimetype="text/csv", as_attachment=True, download_name="resq_incident_report.csv")

@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
