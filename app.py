from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql
from db import get_db_connection
import os
from werkzeug.utils import secure_filename
from datetime import datetime
from calendar import monthrange
from datetime import date
from dateutil.relativedelta import relativedelta 


app = Flask(__name__)
app.secret_key = "study_lounge_secret"

UPLOAD_FOLDER = "static/images"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# DB connection helper
def get_db_connection():
    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="study_lounge_db"
    )
    return conn


@app.route("/")
def home():
    return render_template("home.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/services")
def services():
    return render_template("services.html")


@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        message = request.form['message']

        if not name or not email or not message:
            flash("All fields are required!", "danger")
            return redirect(url_for('contact'))

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO contact_messages (name,email,message) VALUES (%s,%s,%s)",
            (name, email, message)
        )
        conn.commit()
        cursor.close()
        conn.close()

        flash("Your message has been sent successfully!", "success")
        return redirect(url_for('contact'))

    return render_template('contact.html')


@app.route('/admin/messages')
def admin_messages():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM contact_messages ORDER BY created_at DESC")  # newest first
    messages = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('admin_messages.html', messages=messages)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM admin WHERE username=%s AND password=%s",
                       (username, password))
        admin = cursor.fetchone()
        cursor.close()
        conn.close()

        if admin:
            session["admin_logged_in"] = True
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid credentials", "danger")

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
def dashboard():
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Total seats occupied
    cursor.execute("SELECT COUNT(*) as occupied FROM students")
    occupied = cursor.fetchone()['occupied']

    # Assume total capacity (e.g., 100)
    total_seats = 100
    vacant = total_seats - occupied

    # Male / Female count
    cursor.execute("SELECT gender, COUNT(*) as count FROM students GROUP BY gender")
    genders = cursor.fetchall()
    male_count = female_count = 0
    for g in genders:
        if g['gender'] == 'Male':
            male_count = g['count']
        elif g['gender'] == 'Female':
            female_count = g['count']

    # Total income monthly-wise (current year)
    current_year = date.today().year
    income_per_month = {}
    for month in range(1, 13):
        cursor.execute("""
            SELECT SUM(fee) as total 
            FROM students 
            WHERE YEAR(join_date) = %s AND MONTH(join_date) = %s
        """, (current_year, month))
        result = cursor.fetchone()['total']
        income_per_month[month] = result or 0

    # Active subscriptions
    today = date.today()
    cursor.execute("SELECT COUNT(*) as active FROM students WHERE end_date >= %s", (today,))
    active_subscriptions = cursor.fetchone()['active']

    # Expiring this month
    cursor.execute("""
        SELECT COUNT(*) as expiring 
        FROM students 
        WHERE end_date >= %s AND MONTH(end_date) = %s
    """, (today, today.month))
    expiring_subscriptions = cursor.fetchone()['expiring']

    cursor.close()
    conn.close()

    return render_template("dashboard.html",
                           total_seats=total_seats,
                           occupied=occupied,
                           vacant=vacant,
                           male_count=male_count,
                           female_count=female_count,
                           income_per_month=income_per_month,
                           active_subscriptions=active_subscriptions,
                           expiring_subscriptions=expiring_subscriptions)


@app.route("/students/add", methods=["GET", "POST"])
def add_student():
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    # Default form data
    form_data = {"name":"", "phone":"", "email":"", "gender":"", "table_no":"", "fee":"", "subscription_months":1}

    if request.method == "POST":
        # Collect form data
        name = request.form["name"]
        phone = request.form["phone"]
        email = request.form["email"]
        gender = request.form["gender"]
        table_no = request.form["table_no"]
        fee = request.form["fee"]
        subscription_months = int(request.form.get("subscription_months", 1))

        # Save entered values to repopulate form if error
        form_data = {"name": name, "phone": phone, "email": email, "gender": gender,
                     "table_no": table_no, "fee": fee, "subscription_months": subscription_months}

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Check table conflict
        cursor.execute("SELECT * FROM students WHERE table_no=%s", (table_no,))
        existing = cursor.fetchone()
        if existing:
            flash(f"Table No {table_no} is already occupied", "danger")
            cursor.close()
            conn.close()
            return render_template("add_student.html", form_data=form_data)

        # Handle photo upload
        file = request.files.get("photo")
        filename = None
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        # Calculate join_date and end_date
        join_date = datetime.today().date()
        end_date = join_date + relativedelta(months=subscription_months)

        # Insert student into DB
        cursor.execute("""
            INSERT INTO students (name, phone, email, gender, table_no, fee, photo, join_date, end_date)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (name, phone, email, gender, table_no, fee, filename, join_date, end_date))

        conn.commit()
        cursor.close()
        conn.close()

        flash("Student added successfully", "success")
        return redirect(url_for("students"))

    return render_template("add_student.html", form_data=form_data)

@app.route("/students")
def students():
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    search = request.args.get("search", "")
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if search:
        query = "SELECT * FROM students WHERE name LIKE %s OR table_no LIKE %s"
        cursor.execute(query, (f"%{search}%", f"%{search}%"))
    else:
        cursor.execute("SELECT * FROM students")

    students = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template("view_students.html", students=students)


@app.route("/students/edit/<int:id>", methods=["GET", "POST"])
def edit_student(id):
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch student
    cursor.execute("SELECT * FROM students WHERE id=%s", (id,))
    student = cursor.fetchone()

    if not student:
        flash("Student not found", "danger")
        cursor.close()
        conn.close()
        return redirect(url_for("students"))

    # Default form_data for template
    form_data = {
        "name": student["name"],
        "phone": student["phone"],
        "email": student["email"],
        "gender": student["gender"],
        "table_no": student["table_no"],
        "fee": student["fee"],
        "subscription_months": (student["end_date"].month - student["join_date"].month) or 1
    }

    if request.method == "POST":
        # Collect form data
        name = request.form["name"]
        phone = request.form["phone"]
        email = request.form["email"]
        gender = request.form["gender"]
        table_no = request.form["table_no"]
        fee = request.form["fee"]
        subscription_months = int(request.form.get("subscription_months", 1))

        # Update form_data for template in case of error
        form_data = {"name": name, "phone": phone, "email": email, "gender": gender,
                     "table_no": table_no, "fee": fee, "subscription_months": subscription_months}

        # Check table conflict (exclude current student)
        cursor.execute("SELECT * FROM students WHERE table_no=%s AND id!=%s", (table_no, id))
        existing = cursor.fetchone()
        if existing:
            flash(f"Table No {table_no} is already occupied", "danger")
            cursor.close()
            conn.close()
            return render_template("edit_student.html", student=student, form_data=form_data)

        # Handle photo upload
        file = request.files.get("photo")
        filename = student['photo']  # keep old if no new file
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        # Recalculate end_date if subscription changed
        join_date = student["join_date"]
        end_date = join_date + relativedelta(months=subscription_months)

        # Update student
        cursor.execute("""
            UPDATE students
            SET name=%s, phone=%s, email=%s, gender=%s, table_no=%s, fee=%s, photo=%s, end_date=%s
            WHERE id=%s
        """, (name, phone, email, gender, table_no, fee, filename, end_date, id))

        conn.commit()
        cursor.close()
        conn.close()

        flash("Student updated successfully", "success")
        return redirect(url_for("students"))

    cursor.close()
    conn.close()
    return render_template("edit_student.html", student=student, form_data=form_data)


@app.route("/students/delete/<int:id>", methods=["POST"])
def delete_student(id):
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM students WHERE id=%s", (id,))
    conn.commit()
    cursor.close()
    conn.close()

    flash("Student deleted successfully", "success")
    return redirect(url_for("students"))


@app.route("/expiring-students")
def expiring_students():
    if not session.get("admin_logged_in"):
        return redirect(url_for("login"))

    today = date.today()
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch students whose end_date is in this month and >= today
    cursor.execute("""
        SELECT * FROM students 
        WHERE end_date >= %s AND MONTH(end_date) = %s
        ORDER BY end_date ASC
    """, (today, today.month))

    students = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template("view_students.html", students=students)


if __name__ == "__main__":
    app.run(debug=True)
