# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
import sqlite3
import pandas as pd
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os

app = Flask(__name__)
# Upload configuration
UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'png','jpg','jpeg','gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

app.secret_key = 'tutorfind_secret_2025'
DB_NAME = 'tutorfind.db'
# --- DB migration: ensure students table has middle_name column ---
def ensure_db_schema():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    # Add middle_name column if it doesn't exist
    cols = [row[1] for row in cur.execute("PRAGMA table_info('students')").fetchall()]
    if 'middle_name' not in cols:
        try:
            cur.execute("ALTER TABLE students ADD COLUMN middle_name TEXT")
            conn.commit()
        except Exception:
            pass
    conn.close()

# Run migration at import time
ensure_db_schema()




def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def index():
    conn = get_db()
    # fetch published centre photos for homepage slideshow
    home_photos = conn.execute("SELECT filename FROM centre_photos cp JOIN centres c ON cp.centre_id=c.id WHERE c.published=1 ORDER BY cp.ord LIMIT 10").fetchall()
    conn.close()
    return render_template('01_index.html', home_photos=home_photos)

@app.route('/search', methods=['GET', 'POST'])
def search():
    if request.method == 'POST':
        subject = request.form.get('subject', '').lower().strip()
        location = request.form.get('location', '').lower().strip()
    else:
        subject = request.args.get('subject', '').lower().strip()
        location = request.args.get('location', '').lower().strip()
    
    # Check if location matches vedic classes
    if 'vedic' in location or 'vedic classes' in location:
        # Redirect to vedic classes page
        return redirect(url_for('vedic_classes_page'))
    
    # For other searches, you can add logic here in the future
    flash('Search results for: ' + (subject or location))
    return redirect('/')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['centre_id'] = user['centre_id']
            # set display name for navbar
            try:
                if user['role'] == 'student':
                    conn2 = get_db()
                    student = conn2.execute("SELECT first_name, middle_name, last_name FROM students WHERE user_id=?", (user['id'],)).fetchone()
                    conn2.close()
                    if student:
                        fn = student['first_name'] or ''
                        mn = student['middle_name'] or ''
                        ln = student['last_name'] or ''
                        full = ' '.join([n for n in [fn, mn, ln] if n]).strip()
                        session['display_name'] = full if full else user.get('email')
                    else:
                        session['display_name'] = user.get('email')
                elif user['role'] == 'centre':
                    conn2 = get_db()
                    centre = conn2.execute("SELECT name FROM centres WHERE owner_id=?", (user['id'],)).fetchone()
                    conn2.close()
                    session['display_name'] = centre['name'] if centre and centre['name'] else user.get('email')
                else:
                    session['display_name'] = user.get('email')
            except Exception:
                session['display_name'] = user.get('email')
            except Exception:
                session['display_name'] = user.get('email')
            # set centre photo if exists
            try:
                if user['role'] == 'centre':
                    conn3 = get_db()
                    row = conn3.execute("SELECT filename FROM centre_photos WHERE centre_id=? ORDER BY ord LIMIT 1", (session.get('centre_id'),)).fetchone()
                    conn3.close()
                    if row:
                        session['centre_photo'] = row['filename']
            except Exception:
                session['centre_photo'] = None


            
            if user['role'] == 'admin':
                return redirect('/admin')
            elif user['role'] == 'centre':
                return redirect('/centre')
            elif user['role'] == 'student':
                return redirect('/student')
        
        flash('Invalid credentials')
    return render_template('03_login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    role = request.form.get('role', request.args.get('role', 'student'))
    conn = get_db()
    centres = conn.execute("SELECT id, name FROM centres").fetchall()

    if request.method == 'POST':
        email = request.form['email']
        password = generate_password_hash(request.form['password'])

        try:
            c = conn.cursor()
            # create user row first
            c.execute("INSERT INTO users (email, password, role) VALUES (?, ?, ?)", (email, password, role))
            user_id = c.lastrowid

            if role == 'student':
                # insert into students
                c.execute(
                    "INSERT INTO students (first_name, middle_name, last_name, dob, centre_id, user_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (request.form.get('first_name'), request.form.get('middle_name'), request.form.get('last_name'), request.form.get('dob'), None, user_id)
                )
            elif role == 'centre':
                # create centre and link to user
                centre_name = request.form.get('centre_name') or request.form.get('name')
                c.execute("INSERT INTO centres (name, owner_id) VALUES (?, ?)", (centre_name, user_id))
                centre_id = c.lastrowid
                # update user's centre_id field (if schema stores it)
                try:
                    c.execute("UPDATE users SET centre_id=? WHERE id=?", (centre_id, user_id))
                except Exception:
                    pass

            # commit all changes so they persist to the DB file
            conn.commit()
            flash('Account created successfully. Please login.')
            conn.close()
            return redirect('/login')
        except Exception as e:
            # rollback on error and show message
            conn.rollback()
            conn.close()
            flash('Error creating account: ' + str(e))
            return redirect('/register')

    conn.close()
    return render_template('07_register.html', role=role, centres=centres)
    
    conn.close()
    return render_template('07_register.html', role=role, centres=centres)

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

@app.route('/vedic-classes')
def vedic_classes_page():
    """Serve vedic classes page"""
    vedic_path = os.path.join(app.root_path, 'vedic_classes', 'index.html')
    return send_file(vedic_path)


@app.route('/admin')
def admin():
    if session.get('role') != 'admin':
        return redirect('/login')
    conn = get_db()
    users = conn.execute("SELECT id, email, role, centre_id FROM users").fetchall()
    centres = conn.execute("SELECT * FROM centres").fetchall()
    students = conn.execute("SELECT s.id, s.first_name, s.middle_name, s.last_name, s.dob, s.centre_id, u.email as user_email FROM students s LEFT JOIN users u ON s.user_id = u.id").fetchall()
    photos = conn.execute("SELECT * FROM centre_photos").fetchall()
    conn.close()
    return render_template('04_admin.html', users=users, centres=centres, students=students, photos=photos)
@app.route('/admin/export', methods=['POST'])
def admin_export():
    if session.get('role') != 'admin':
        return redirect('/login')
    
    conn = get_db()
    df = pd.read_sql_query("""
        SELECT s.first_name, s.middle_name, s.last_name,
               s.first_name || ' ' || IFNULL(s.middle_name,'') || ' ' || s.last_name AS full_name,
               s.father_name, s.dob,
               a.date, a.status
        FROM students s
        LEFT JOIN attendance a ON s.id = a.student_id
    """, conn)
    conn.close()
    
    pivot = df.pivot_table(index=['first_name', 'middle_name', 'last_name', 'full_name', 'father_name', 'dob'],
                          columns='date', values='status', aggfunc='first').reset_index()
    pivot.columns.name = None
    
    output = 'full_attendance.xlsx'
    pivot.to_excel(output, index=False)
    return send_file(output, as_attachment=True)

@app.route('/centre')
def centre():
    if session.get('role') != 'centre':
        return redirect('/login')
    centre_id = session.get('centre_id')
    conn = get_db()
    centre = conn.execute('SELECT * FROM centres WHERE id=?', (centre_id,)).fetchone()
    photos = conn.execute('SELECT filename FROM centre_photos WHERE centre_id=? ORDER BY ord', (centre_id,)).fetchall()
    conn.close()
    return render_template('05_centre_dashboard.html', centre=centre, photos=photos)
@app.route('/centre/mark_attendance', methods=['POST'])
def mark_attendance():
    if session.get('role') != 'centre':
        return redirect('/login')
    
    centre_id = session['centre_id']
    month = request.form['month']
    
    conn = get_db()
    c = conn.cursor()
    
    for key in request.form:
        if key.startswith('att_'):
            _, student_id, date = key.split('_')
            status = request.form[key]
            student_id = int(student_id)
            
            student = conn.execute("SELECT centre_id FROM students WHERE id=?", (student_id,)).fetchone()
            if student and student['centre_id'] == centre_id:
                c.execute("REPLACE INTO attendance (student_id, date, status) VALUES (?, ?, ?)",
                         (student_id, date, status))
    
    conn.commit()
    conn.close()
    flash('Attendance saved!')
    return redirect(f'/centre?month={month}')

@app.route('/centre/export', methods=['POST'])
def centre_export():
    if session.get('role') != 'centre':
        return redirect('/login')
    
    centre_id = session['centre_id']
    month = datetime.now().strftime('%Y-%m')
    
    conn = get_db()
    df = pd.read_sql_query("""
        SELECT s.first_name, s.middle_name, s.last_name,
               s.first_name || ' ' || IFNULL(s.middle_name,'') || ' ' || s.last_name AS full_name,
               s.father_name, s.dob,
               a.date, a.status
        FROM students s
        LEFT JOIN attendance a ON s.id = a.student_id AND a.date LIKE ?
        WHERE s.centre_id = ?
    """, conn, params=(month + '%', centre_id))
    conn.close()
    
    pivot = df.pivot_table(index=['first_name', 'middle_name', 'last_name', 'full_name', 'father_name', 'dob'],
                          columns='date', values='status', aggfunc='first').reset_index()
    pivot.columns.name = None
    
    output = f'attendance_{centre_id}_{month}.xlsx'
    pivot.to_excel(output, index=False)
    return send_file(output, as_attachment=True)

@app.route('/student')
def student():
    if session.get('role') != 'student':
        return redirect('/login')
    
    user_id = session['user_id']
    month = request.args.get('month', datetime.now().strftime('%Y-%m'))
    
    conn = get_db()
    student = conn.execute("SELECT * FROM students WHERE user_id=?", (user_id,)).fetchone()
    
    records = conn.execute("SELECT date, status FROM attendance WHERE student_id=? AND date LIKE ? ORDER BY date",
                          (student['id'], month + '%')).fetchall()
    
    present_dates = [r['date'] for r in records if r['status'] == 'P']
    
    months = [ (datetime(2025, m, 1).strftime('%Y-%m')) for m in range(1, 13) ]
    
    conn.close()
    return render_template('06_student_profile.html', 
                          student=student, records=records, 
                          present_dates=present_dates, months=months,
                          current_month=month)




# --- Added helper routes to avoid 404 for linked pages ---
@app.route('/admin/centres')
def admin_centres():
    # linked from admin page; redirect to admin overview
    return redirect(url_for('admin'))

@app.route('/admin/users')
def admin_users():
    # linked from admin page; redirect to admin overview
    return redirect(url_for('admin'))

@app.route('/centre/students')
def centre_students():
    # linked from centre dashboard; redirect to centre overview
    return redirect(url_for('centre'))
# --- end additions ---

if __name__ == '__main__':
    import socket, time
    port = 5000
    # try up to 10 consecutive ports if the default is busy
    for attempt in range(10):
        try:
            print(f"Attempting to start Flask on port {port}")
            app.run(host='0.0.0.0', port=port, debug=True)
            break
        except OSError as e:
            print(f"Port {port} in use, trying port {port+1}")
            port += 1
            time.sleep(0.5)
    else:
        print('Failed to bind to ports 5000-5009. Start the app manually with an available port.')


@app.route('/centre/upload_photos', methods=['POST'])
def centre_upload_photos():
    if session.get('role') != 'centre':
        return redirect('/login')
    centre_id = session.get('centre_id')
    if not centre_id:
        flash('Invalid centre.')
        return redirect('/centre')
    files = request.files.getlist('photos')
    saved = []
    conn = get_db()
    cur = conn.cursor()
    upload_folder = os.path.join(app.root_path, app.config.get('UPLOAD_FOLDER', 'static/uploads'))
    dest = os.path.join(upload_folder, f"centre_{centre_id}")
    os.makedirs(dest, exist_ok=True)
    # get current max ord
    cur.execute("SELECT COALESCE(MAX(ord), 0) FROM centre_photos WHERE centre_id=?", (centre_id,))
    row = cur.fetchone()
    start_ord = row[0] if row else 0
    for i, file in enumerate(files):
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filename = f"{int(time.time())}_{i}_{filename}"
            path = os.path.join(dest, filename)
            file.save(path)
            # store relative path for serving: uploads/centre_<id>/filename
            relpath = os.path.join('uploads', f"centre_{centre_id}", filename)
            cur.execute("INSERT INTO centre_photos (centre_id, filename, ord) VALUES (?, ?, ?)", (centre_id, relpath, start_ord + i + 1))
            saved.append(relpath)
    conn.commit()
    conn.close()
    flash(f'Uploaded {len(saved)} photos.')
    return redirect('/centre')

@app.route('/centre/publish', methods=['POST'])
def centre_publish():
    if session.get('role') != 'centre':
        return redirect('/login')
    centre_id = session.get('centre_id')
    action = request.form.get('action', 'publish')
    conn = get_db()
    cur = conn.cursor()
    if action == 'publish':
        cur.execute("UPDATE centres SET published=1 WHERE id=?", (centre_id,))
    else:
        cur.execute("UPDATE centres SET published=0 WHERE id=?", (centre_id,))
    conn.commit()
    conn.close()
    flash('Publish status updated.')
    return redirect('/centre')



@app.route('/admin/toggle_publish', methods=['POST'])
def admin_toggle_publish():
    if session.get('role') != 'admin':
        return redirect('/login')
    centre_id = request.form.get('centre_id')
    action = request.form.get('action')
    conn = get_db()
    cur = conn.cursor()
    if action == 'publish':
        cur.execute("UPDATE centres SET published=1 WHERE id=?", (centre_id,))
    elif action == 'unpublish':
        cur.execute("UPDATE centres SET published=0 WHERE id=?", (centre_id,))
    conn.commit()
    conn.close()
    flash('Centre publish status updated.')
    return redirect('/admin')
