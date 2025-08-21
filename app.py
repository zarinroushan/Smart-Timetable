# app.py
import io
import uuid, time, math
from datetime import datetime

from flask import (
    Flask, render_template, request, redirect, url_for, flash,
    send_file, session, jsonify
)
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

from models import db, User, Subject, Timetable, Classroom, StudentGroup, TeacherAvailability, AttendanceRecord
from scheduler import generate_timetable
from utils import make_token, read_token, haversine_km

import qrcode



APP_SECRET = "change-this-secret"  # replace for production
QR_SALT = "attendance-qr"

app = Flask(__name__)
app.config['SECRET_KEY'] = APP_SECRET
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///hh310.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(uid):
    return User.query.get(int(uid))

# ---------- Helpers ----------
def role_required(role):
    def deco(fn):
        def wrap(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role != role:
                flash("Permission denied.", "danger")
                return redirect(url_for('index'))
            return fn(*args, **kwargs)
        wrap.__name__ = fn.__name__
        return wrap
    return deco

# ---------- Auth ----------
@app.route("/")
def index():
    return render_template("index.html")

# @app.route("/register", methods=["GET","POST"])
# def register():
#     if request.method == "POST":
#         email = request.form["email"].strip().lower()
#         password = request.form["password"]
#         role = request.form["role"]
#         roll = request.form.get("roll_number") or None
#         group_name = request.form.get("group_name") or None

#         if User.query.filter_by(email=email).first():
#             flash("Email exists.", "danger"); return redirect(url_for("register"))

#         group = None
#         if role == "student":
#             group = StudentGroup.query.filter_by(name=group_name).first()
#             if not group:
#                 group = StudentGroup(name=group_name)
#                 db.session.add(group); db.session.commit()

#         user = User(email=email, password=generate_password_hash(password),
#                     role=role, roll_number=roll, group_id=(group.id if group else None))
#         db.session.add(user); db.session.commit()
#         flash("Registered. Please login.", "success")
#         return redirect(url_for("login"))
#     return render_template("register.html")
# @app.route("/register", methods=["GET","POST"])
# def register():
#     if request.method == "POST":
#         email = request.form["email"].strip().lower()
#         password = request.form["password"]
#         role = request.form["role"]
#         roll = request.form.get("roll_number")
#         if not roll:   # convert empty string "" into None
#             roll = None
#         group_name = request.form.get("group_name") or None

#         if User.query.filter_by(email=email).first():
#             flash("Email exists.", "danger")
#             return redirect(url_for("register"))

#         group = None
#         if role == "student":
#             group = StudentGroup.query.filter_by(name=group_name).first()
#             if not group:
#                 group = StudentGroup(name=group_name)
#                 db.session.add(group)
#                 db.session.commit()

#         user = User(
#             email=email, 
#             password=generate_password_hash(password),
#             role=role, 
#             roll_number=roll, 
#             group_id=(group.id if group else None)
#         )
#         db.session.add(user)
#         db.session.commit()

#         flash("Registered. Please login.", "success")
#         return redirect(url_for("login"))
#     return render_template("register.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form["role"]

        # clean roll number → None if empty
        roll = request.form.get("roll_number")
        if not roll:
            roll = None

        # clean group name → None if empty
        group_name = request.form.get("group_name")
        if not group_name or not group_name.strip():
            group_name = None

        # prevent duplicate emails
        if User.query.filter_by(email=email).first():
            flash("Email exists.", "danger")
            return redirect(url_for("register"))

        group = None
        if role == "student":
            if not group_name:
                flash("Students must provide a group name.", "danger")
                return redirect(url_for("register"))
            
            group = StudentGroup.query.filter_by(name=group_name).first()
            if not group:
                group = StudentGroup(name=group_name)
                db.session.add(group)
                db.session.commit()

        user = User(
            email=email,
            password=generate_password_hash(password),
            role=role,
            roll_number=roll,
            group_id=(group.id if group else None)
        )
        db.session.add(user)
        db.session.commit()

        flash("Registered. Please login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        u = User.query.filter_by(email=email).first()
        if u and check_password_hash(u.password, password):
            login_user(u)
            return redirect(url_for(f"{u.role}_dashboard"))
        flash("Invalid credentials.", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))

# # ---------- Admin ----------
# @app.route("/admin/dashboard")
# @login_required
# @role_required("admin")
# def admin_dashboard():
#     subjects = Subject.query.all()
#     teachers = User.query.filter_by(role="teacher").all()
#     groups = StudentGroup.query.all()
#     rooms = Classroom.query.all()
#     timetable = Timetable.query.order_by(Timetable.day, Timetable.time_slot).all()

#     # Defaulters: <75%
#     defaulter_rows = []
#     students = User.query.filter_by(role="student").all()
#     for s in students:
#         # total classes scheduled for their group
#         total = Timetable.query.filter_by(group_id=s.group_id).count()
#         present = AttendanceRecord.query.filter_by(student_id=s.id).count()
#         pct = round((present/total*100), 2) if total else 0
#         if total and pct < 75:
#             defaulter_rows.append((s, pct, present, total))

#     return render_template("admin_dashboard.html",
#                            subjects=subjects, teachers=teachers, groups=groups,
#                            rooms=rooms, timetable=timetable, defaulters=defaulter_rows)
# ---------- Admin ---------- incorrect
# @app.route("/admin/dashboard")
# @login_required
# @role_required("admin")
# def admin_dashboard():
#     subjects = Subject.query.all()
#     teachers = User.query.filter_by(role="teacher").all()
#     groups = StudentGroup.query.all()
#     rooms = Classroom.query.all()
#     timetable = Timetable.query.order_by(Timetable.day, Timetable.time_slot).all()

#     # Defaulters: <75%
#     defaulter_rows = []
#     students = User.query.filter_by(role="student").all()
#     for s in students:
#         # total classes scheduled for their group
#         total = Timetable.query.filter_by(group_id=s.group_id).count()
#         present = AttendanceRecord.query.filter_by(student_id=s.id).count()
#         pct = round((present / total * 100), 2) if total else 0
#         if total and pct < 75:
#             defaulter_rows.append((s, pct, present, total))

#     # ✅ NEW: timetable generation results
#     summary = session.pop("tt_summary", {})
#     conflicts = session.pop("tt_conflicts", [])


#     return render_template(
#         "admin_dashboard.html",
#         subjects=subjects,
#         teachers=teachers,
#         groups=groups,
#         rooms=rooms,
#         timetable=timetable,
#         defaulters=defaulter_rows,
#         summary=summary,
#         conflicts=conflicts
#     )

@app.route("/admin/dashboard")
@login_required
def admin_dashboard():
    if current_user.role != "admin":
        flash("Unauthorized access", "danger")
        return redirect(url_for("login"))

    teachers = User.query.filter_by(role="teacher").all()
    groups = StudentGroup.query.all()
    rooms = Classroom.query.all()
    timetable = Timetable.query.all()

    # Example defaulters (students <75%)
    defaulters = []
    students = User.query.filter_by(role="student").all()
    for s in students:
        total = AttendanceRecord.query.filter_by(student_id=s.id).count()
        # present = AttendanceRecord.query.filter_by(student_id=s.id, present=True).count()
        present = AttendanceRecord.query.filter_by(student_id=s.id).count()
        if total > 0:
            pct = round(present / total * 100, 1)
            if pct < 75:
                defaulters.append((s, pct, present, total))

    # ✅ Pull from session so generation results are shown
    summary = session.get("tt_summary", {})
    conflicts = session.get("tt_conflicts", [])

    return render_template(
        "admin_dashboard.html",
        teachers=teachers,
        groups=groups,
        rooms=rooms,
        timetable=timetable,
        defaulters=defaulters,
        summary=summary,
        conflicts=conflicts
    )


# @app.route("/admin/add_subject", methods=["POST"])
# @login_required
# @role_required("admin")
# def add_subject():
#     name = request.form["name"]
#     code = request.form["code"]
#     teacher_id = int(request.form["teacher_id"])
#     group_id = int(request.form["group_id"])
#     freq = int(request.form.get("freq_per_week", 2))
#     if Subject.query.filter_by(code=code).first():
#         flash("Subject code exists.", "danger"); return redirect(url_for("admin_dashboard"))
#     s = Subject(name=name, code=code, teacher_id=teacher_id, group_id=group_id, freq_per_week=freq)
#     db.session.add(s); db.session.commit()
#     flash("Subject added.", "success")
#     return redirect(url_for("admin_dashboard"))
# @app.route("/admin/add_subject", methods=["POST"])
# @login_required
# @role_required("admin")
# def add_subject():
#     name = request.form.get("name")
#     code = request.form.get("code")
#     teacher_id = request.form.get("teacher_id")
#     group_id = request.form.get("group_id")
#     freq = request.form.get("freq_per_week", 2)

#     if not (name and code and teacher_id and group_id):
#         flash("All fields are required.", "danger")
#         return redirect(url_for("admin_dashboard"))

#     # convert safely
#     teacher_id = int(teacher_id)
#     group_id = int(group_id)
#     freq = int(freq)

#     if Subject.query.filter_by(code=code).first():
#         flash("Subject code exists.", "danger")
#         return redirect(url_for("admin_dashboard"))

#     s = Subject(
#         name=name,
#         code=code,
#         teacher_id=teacher_id,
#         group_id=group_id,
#         freq_per_week=freq
#     )
#     db.session.add(s)
#     db.session.commit()

#     flash("Subject added.", "success")
#     return redirect(url_for("admin_dashboard"))
@app.route("/admin/add_subject", methods=["POST"])
@login_required
@role_required("admin")
def add_subject():
    # NOTE: match the form field names in admin_dashboard.html
    name = request.form.get("subject_name", "").strip()
    code = request.form.get("subject_code", "").strip()
    teacher_id = request.form.get("teacher_id", "").strip()
    group_name = request.form.get("group", "").strip()
    freq = request.form.get("freq_per_week", "2").strip()

    if not (name and code and teacher_id and group_name and freq):
        flash("All fields are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    # Convert & validate
    try:
        teacher_id = int(teacher_id)
        freq = int(freq)
    except ValueError:
        flash("Invalid teacher or frequency.", "danger")
        return redirect(url_for("admin_dashboard"))

    # Find (or create) the group by name
    group = StudentGroup.query.filter_by(name=group_name).first()
    if not group:
        group = StudentGroup(name=group_name)
        db.session.add(group)
        db.session.commit()

    # Unique subject code guard
    if Subject.query.filter_by(code=code).first():
        flash("Subject code already exists.", "danger")
        return redirect(url_for("admin_dashboard"))

    s = Subject(
        name=name,
        code=code,
        teacher_id=teacher_id,
        group_id=group.id,
        freq_per_week=freq
    )
    db.session.add(s)
    db.session.commit()

    flash("Subject added.", "success")
    return redirect(url_for("admin_dashboard"))



@app.route("/admin/add_availability", methods=["POST"])
@login_required
@role_required("admin")
def add_availability():
    teacher_id = int(request.form["teacher_id"])
    day = request.form["day"]; slot = request.form["slot"]
    if not TeacherAvailability.query.filter_by(teacher_id=teacher_id, day=day, time_slot=slot).first():
        db.session.add(TeacherAvailability(teacher_id=teacher_id, day=day, time_slot=slot))
        db.session.commit()
    flash("Availability saved.", "success")
    return redirect(url_for("admin_dashboard"))

# @app.route("/admin/add_room", methods=["POST"])
# @login_required
# @role_required("admin")
# def add_room():
#     name = request.form["name"]
#     cap = int(request.form["capacity"])
#     lat = request.form.get("lat")
#     lng = request.form.get("lng")

#     lat = float(lat) if lat else None
#     lng = float(lng) if lng else None

#     # ❌ Removed uniqueness check on name
#     # Allow same room name to be added multiple times

#     r = Classroom(name=name, capacity=cap, lat=lat, lng=lng)
#     db.session.add(r)
#     db.session.commit()

#     flash(f"Room '{name}' added with capacity {cap}.", "success")
#     return redirect(url_for("admin_dashboard"))

@app.route('/add_room', methods=['POST'])
def add_room():
    room_name = request.form.get('room_name')
    capacity = request.form.get('capacity')
    latitude = request.form.get('latitude')
    longitude = request.form.get('longitude')

    if not room_name or not capacity or not latitude or not longitude:
        flash("All fields are required.", "error")
        return redirect(url_for('admin_dashboard'))

    try:
        room = Classroom(
            name=room_name,
            capacity=int(capacity),
            lat=float(latitude),
            lng=float(longitude)
        )
        db.session.add(room)
        db.session.commit()
        flash("Room added successfully ✅", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error adding room: {str(e)}", "error")

    return redirect(url_for('admin_dashboard'))







#FOR UNIQUE ROOMS
# @app.route("/admin/add_room", methods=["POST"])
# @login_required
# @role_required("admin")
# def add_room():
#     name = request.form["name"]; cap = int(request.form["capacity"])
#     lat = request.form.get("lat"); lng = request.form.get("lng")
#     lat = float(lat) if lat else None; lng = float(lng) if lng else None
#     if Classroom.query.filter_by(name=name).first():
#         flash("Room exists.", "danger"); return redirect(url_for("admin_dashboard"))
#     r = Classroom(name=name, capacity=cap, lat=lat, lng=lng)
#     db.session.add(r); db.session.commit()
#     flash("Room added.", "success")
#     return redirect(url_for("admin_dashboard"))
#FOR UNIQUE ROOMS

# @app.route("/admin/add_availability", methods=["POST"])
# @login_required
# @role_required("admin")
# def add_availability():
#     teacher_id = int(request.form["teacher_id"])
#     day = request.form["day"]; slot = request.form["slot"]
#     if not TeacherAvailability.query.filter_by(teacher_id=teacher_id, day=day, time_slot=slot).first():
#         db.session.add(TeacherAvailability(teacher_id=teacher_id, day=day, time_slot=slot))
#         db.session.commit()
#     flash("Availability saved.", "success")
#     return redirect(url_for("admin_dashboard"))

# @app.route("/admin/generate_timetable")
# @login_required
# @role_required("admin")
# def admin_generate_tt():
#     summary, conflicts = generate_timetable()
#     msg = f"Generated. Unmet subjects: {summary.get('unmet_subjects',[])}. Conflicts: {len(conflicts)}"
#     flash(msg, "info")
#     return redirect(url_for("admin_dashboard"))
#from flask import session

# @app.route("/admin/generate_timetable")
# @login_required
# @role_required("admin")
# def admin_generate_tt():
#     summary, conflicts = generate_timetable()
#     session["tt_summary"] = summary
#     session["tt_conflicts"] = conflicts
#     flash("Timetable generated.", "success")
#     return redirect(url_for("admin_dashboard"))
@app.route("/admin/generate_timetable", methods=["POST", "GET"])
@login_required
@role_required("admin")
def admin_generate_tt():
    summary, conflicts = generate_timetable()
    session["tt_summary"] = summary
    session["tt_conflicts"] = conflicts
    flash("Timetable generated.", "success")
    return redirect(url_for("admin_dashboard"))



# ✅ Defaulters view (HTML table inside defaulters.html)
@app.route("/admin/defaulters")
@login_required
@role_required("admin")
def admin_defaulters():
    defaulters = []
    for s in User.query.filter_by(role="student").all():
        total = Timetable.query.filter_by(group_id=s.group_id).count()
        present = AttendanceRecord.query.filter_by(student_id=s.id).count()
        pct = round((present / total * 100), 2) if total else 0
        if total and pct < 75:
            defaulters.append({
                "roll": s.roll_number,
                "email": s.email,
                "percent": pct,
                "present": present,
                "total": total
            })
    return render_template("defaulters.html", defaulters=defaulters)
# ✅ Defaulters export (Excel)
from openpyxl import Workbook
@app.route("/admin/export_defaulters")
@login_required
@role_required("admin")
def export_defaulters():
    wb = Workbook(); ws = wb.active; ws.title="Defaulters"
    ws.append(["Roll", "Email", "Percent", "Present", "Total"])
    for s in User.query.filter_by(role="student").all():
        total = Timetable.query.filter_by(group_id=s.group_id).count()
        present = AttendanceRecord.query.filter_by(student_id=s.id).count()
        pct = round((present/total*100), 2) if total else 0
        if total and pct < 75:
            ws.append([s.roll_number, s.email, pct, present, total])
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="defaulters.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# @app.route("/admin/dashboard")
# @login_required
# def admin_dashboard():
#     if current_user.role != "admin":
#         flash("Unauthorized access", "danger")
#         return redirect(url_for("login"))

#     teachers = User.query.filter_by(role="teacher").all()
#     groups = StudentGroup.query.all()
#     rooms = Classroom.query.all()
#     timetable = Timetable.query.all()

#     # ✅ Defaulters (students <75%)
#     defaulters = []
#     students = User.query.filter_by(role="student").all()
#     for s in students:
#         total = Timetable.query.filter_by(group_id=s.group_id).count()
#         present = AttendanceRecord.query.filter_by(student_id=s.id).count()
#         pct = round((present / total * 100), 1) if total else 0
#         if total and pct < 75:
#             defaulters.append((s, pct, present, total))

#     # ✅ Pull from session so generation results are shown
#     summary = session.get("tt_summary", {})
#     conflicts = session.get("tt_conflicts", [])

#     return render_template(
#         "admin_dashboard.html",
#         teachers=teachers,
#         groups=groups,
#         rooms=rooms,
#         timetable=timetable,
#         defaulters=defaulters,   # <-- pass to template
#         summary=summary,
#         conflicts=conflicts
#     )


# # ---------- Teacher ----------
# @app.route("/teacher/dashboard")
# @login_required
# @role_required("teacher")
# def teacher_dashboard():
#     schedule = Timetable.query.filter_by(teacher_id=current_user.id).all()
#     return render_template("teacher_dashboard.html", schedule=schedule)

# @app.route("/teacher/qr/<int:tt_id>")
# @login_required
# @role_required("teacher")
# def teacher_qr(tt_id):
#     # issue a short-lived token
#     token = make_token(APP_SECRET, {"timetable_id": tt_id, "issued": datetime.utcnow().isoformat()}, QR_SALT)
#     img_buf = io.BytesIO()
#     qrcode.make(token).save(img_buf); img_buf.seek(0)
#     return send_file(img_buf, mimetype="image/png")

@app.route("/teacher/dashboard")
@login_required
@role_required("teacher")
def teacher_dashboard():
    schedule = Timetable.query.filter_by(teacher_id=current_user.id).all()
    return render_template("teacher_dashboard.html", schedule=schedule)


@app.route("/teacher/qr/<int:tt_id>")
@login_required
@role_required("teacher")
def teacher_qr(tt_id):
    """Show QR in browser"""
    tt = Timetable.query.get_or_404(tt_id)
    if tt.subject.teacher_id != current_user.id:
        flash("Not your class.", "danger")
        return redirect(url_for("teacher_dashboard"))

    token = make_token(APP_SECRET, {"timetable_id": tt.id, "issued": datetime.utcnow().isoformat()}, QR_SALT)

    img_buf = io.BytesIO()
    qrcode.make(token).save(img_buf)
    img_buf.seek(0)
    return send_file(img_buf, mimetype="image/png")


@app.route("/teacher/qr_download/<int:tt_id>")
@login_required
@role_required("teacher")
def teacher_qr_download(tt_id):
    """Download QR as a file"""
    tt = Timetable.query.get_or_404(tt_id)
    if tt.subject.teacher_id != current_user.id:
        flash("Not your class.", "danger")
        return redirect(url_for("teacher_dashboard"))

    token = make_token(APP_SECRET, {"timetable_id": tt.id, "issued": datetime.utcnow().isoformat()}, QR_SALT)

    img_buf = io.BytesIO()
    qrcode.make(token).save(img_buf)
    img_buf.seek(0)
    return send_file(
        img_buf,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"qr_class_{tt.id}.png"
    )


# ---------- Student ----------
@app.route("/student/dashboard")
@login_required
@role_required("student")
def student_dashboard():
    group_id = current_user.group_id
    schedule = Timetable.query.filter_by(group_id=group_id).all()
    total = len(schedule)
    present = AttendanceRecord.query.filter_by(student_id=current_user.id).count()
    pct = round((present/total*100), 2) if total else 0
    return render_template("student_dashboard.html",
                           schedule=schedule, total_classes=total, attended_classes=present, percentage=pct)

@app.route("/student/mark", methods=["POST"])
@login_required
@role_required("student")
def student_mark():
    token = request.form["qr_token"]
    lat = request.form.get("lat"); lng = request.form.get("lng")
    lat = float(lat) if lat else None; lng = float(lng) if lng else None
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)

    try:
        data = read_token(APP_SECRET, token, QR_SALT, max_age_seconds=600)  # 10 minutes
        tt_id = int(data["timetable_id"])
        tt = Timetable.query.get(tt_id)
        if not tt or tt.group_id != current_user.group_id:
            flash("Invalid class for you.", "danger"); return redirect(url_for("student_dashboard"))

        # Time window sanity (optional, simple): only between :00 and :59 of slot hour
        # Skipped detailed parsing for brevity in hackathon

        # Geofence (optional): if room has lat/lng, enforce <=100m
        room = tt.classroom
        if room and room.lat and room.lng and lat and lng:
            dist = haversine_km(room.lat, room.lng, lat, lng)
            if dist is not None and dist > 0.1:  # 0.1 km = 100m
                flash("You are not in class (geo check).", "danger"); return redirect(url_for("student_dashboard"))

        # One mark per student per class
        if AttendanceRecord.query.filter_by(student_id=current_user.id, timetable_id=tt_id).first():
            flash("Already marked.", "warning"); return redirect(url_for("student_dashboard"))

        ar = AttendanceRecord(student_id=current_user.id, timetable_id=tt_id,
                              lat=lat, lng=lng, ip=client_ip)
        db.session.add(ar); db.session.commit()
        flash("Attendance marked.", "success")
    except Exception:
        flash("Invalid or expired QR.", "danger")

    return redirect(url_for("student_dashboard"))

# ---------- CLI init ----------
# @app.cli.command("init-db")
# def init_db():
#     with app.app_context():
#         db.create_all()
#         # seed one group, one teacher, one student, one room for quick demo
#         if not StudentGroup.query.first():
#             g = StudentGroup(name="CSE-A"); db.session.add(g); db.session.commit()
#         if not User.query.filter_by(role="teacher").first():
#             t = User(email="teacher@demo.com", password=generate_password_hash("pass"), role="teacher")
#             db.session.add(t)
#         if not User.query.filter_by(role="student").first():
#             s = User(email="student@demo.com", password=generate_password_hash("pass"), role="student",
#                      roll_number="CSEA001", group_id=StudentGroup.query.first().id)
#             db.session.add(s)
#         if not User.query.filter_by(role="admin").first():
#             a = User(email="admin@demo.com", password=generate_password_hash("pass"), role="admin")
#             db.session.add(a)
#         if not Classroom.query.first():
#             db.session.add(Classroom(name="Room-101", capacity=60, lat=None, lng=None))
#         db.session.commit()
#         print("DB initialized with demo users (admin/teacher/student all 'pass').")

# if __name__ == "__main__":
#     with app.app_context():
#         db.create_all()
#     app.run(debug=True)

# @app.cli.command("init-db")
# def init_db():
#     """Initialize the database with demo users (admin, teacher, student)."""
#     db.drop_all()
#     db.create_all()

#     from werkzeug.security import generate_password_hash

#     # --- Admin ---
#     admin = User(
#         email="admin@college.com",
#         password=generate_password_hash("adminpass"),
#         role="admin"
#     )
#     db.session.add(admin)

#     # --- Teacher ---
#     teacher = User(
#         email="teacher@college.com",
#         password=generate_password_hash("teacherpass"),
#         role="teacher"
#     )
#     db.session.add(teacher)

#     # --- Student ---
#     student = User(
#         email="student@college.com",
#         password=generate_password_hash("studentpass"),
#         role="student",
#         roll_number="S001"
#     )
#     db.session.add(student)

#     db.session.commit()
#     print("✅ Database initialized with demo users:")
#     print("   Admin   -> admin@college.com / adminpass")
#     print("   Teacher -> teacher@college.com / teacherpass")
#     print("   Student -> student@college.com / studentpass")



@app.cli.command("init-db")
def init_db():
    """Initialize the database with only Admin, teachers/students will self-register."""
    db.drop_all()
    db.create_all()

    from werkzeug.security import generate_password_hash

    # --- Admin only ---
    admin = User(
        email="admin@college.com",
        password=generate_password_hash("adminpass"),
        role="admin"
    )
    db.session.add(admin)
    db.session.commit()

    print("✅ Database initialized with Admin:")
    print("   Admin -> admin@college.com / adminpass")
    print("Teachers & Students: please register from /register")
