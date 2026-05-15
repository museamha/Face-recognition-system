import cv2
import os
import time
import glob
from flask import Flask, request, render_template, redirect, url_for, jsonify
from datetime import date, datetime
import numpy as np
from sklearn.neighbors import KNeighborsClassifier
import pandas as pd
import joblib

# Defining Flask App
app = Flask(__name__)

nimgs = 10

# Saving Date today in 2 different formats
datetoday = date.today().strftime("%m_%d_%y")
datetoday2 = date.today().strftime("%d-%B-%Y")

# Face detector
face_detector = cv2.CascadeClassifier('haarcascade_frontalface_default.xml')

# Paths
STUDENTS_CSV = 'static/students.csv'
ATTENDANCE_DIR = 'Attendance'
FACES_DIR = 'static/faces'

# ==================== SETUP ====================

# Create required directories
for d in [ATTENDANCE_DIR, 'static', FACES_DIR]:
    if not os.path.isdir(d):
        os.makedirs(d)

# Create today's attendance file if it doesn't exist
if f'Attendance-{datetoday}.csv' not in os.listdir(ATTENDANCE_DIR):
    with open(f'{ATTENDANCE_DIR}/Attendance-{datetoday}.csv', 'w') as f:
        f.write('StudentID,Time')

# Create students database if it doesn't exist
if not os.path.exists(STUDENTS_CSV):
    df = pd.DataFrame(columns=[
        'StudentID', 'FirstName', 'MiddleName', 'LastName',
        'Age', 'Gender', 'Class', 'Section', 'FolderName', 'RegisteredDate'
    ])
    df.to_csv(STUDENTS_CSV, index=False)


# ==================== MIGRATION ====================

def migrate_existing_faces():
    """Auto-import existing face folders that aren't in students.csv yet."""
    if not os.path.exists(STUDENTS_CSV):
        return

    df = pd.read_csv(STUDENTS_CSV)
    existing_folders = set(df['FolderName'].astype(str).tolist()) if len(df) > 0 else set()

    face_folders = os.listdir(FACES_DIR)
    for folder in face_folders:
        if folder in existing_folders:
            continue
        # Parse old format: name_id
        parts = folder.split('_')
        if len(parts) >= 2:
            name = '_'.join(parts[:-1])
            student_id = parts[-1]
        else:
            name = folder
            student_id = folder

        new_row = pd.DataFrame([{
            'StudentID': student_id,
            'FirstName': name,
            'MiddleName': '',
            'LastName': '',
            'Age': '',
            'Gender': '',
            'Class': '',
            'Section': '',
            'FolderName': folder,
            'RegisteredDate': date.today().strftime("%Y-%m-%d")
        }])
        df = pd.concat([df, new_row], ignore_index=True)

    df.to_csv(STUDENTS_CSV, index=False)


def migrate_attendance_files():
    """Migrate old attendance CSVs (Name,Roll,Time) to new format (StudentID,Time)."""
    for fname in os.listdir(ATTENDANCE_DIR):
        if not fname.endswith('.csv'):
            continue
        fpath = os.path.join(ATTENDANCE_DIR, fname)
        try:
            df = pd.read_csv(fpath, dtype=str)
            if 'Roll' in df.columns and 'StudentID' not in df.columns:
                # Old format: Name,Roll,Time → new format: StudentID,Time
                new_df = pd.DataFrame()
                new_df['StudentID'] = df['Roll']
                new_df['Time'] = df['Time']
                new_df.to_csv(fpath, index=False)
                print(f'  Migrated: {fname}')
        except Exception as e:
            print(f'  Error migrating {fname}: {e}')


# Run migrations on startup
migrate_existing_faces()
migrate_attendance_files()


# ==================== HELPER FUNCTIONS ====================

def load_students():
    """Load the students database."""
    if os.path.exists(STUDENTS_CSV):
        df = pd.read_csv(STUDENTS_CSV, dtype=str).fillna('')
        return df
    return pd.DataFrame(columns=[
        'StudentID', 'FirstName', 'MiddleName', 'LastName',
        'Age', 'Gender', 'Class', 'Section', 'FolderName', 'RegisteredDate'
    ])


def save_student(student_data):
    """Append a new student to the database."""
    df = load_students()
    new_row = pd.DataFrame([student_data])
    df = pd.concat([df, new_row], ignore_index=True)
    df.to_csv(STUDENTS_CSV, index=False)


def get_student_by_folder(folder_name):
    """Look up a student by their face folder name."""
    df = load_students()
    match = df[df['FolderName'] == folder_name]
    if len(match) > 0:
        return match.iloc[0].to_dict()
    return None


def totalreg():
    return len(load_students())


def extract_faces(img):
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        face_points = face_detector.detectMultiScale(gray, 1.2, 5, minSize=(20, 20))
        return face_points
    except:
        return []


knn_model = None

def get_model():
    global knn_model
    if knn_model is None:
        try:
            knn_model = joblib.load('static/face_recognition_model.pkl')
        except:
            return None
    return knn_model


def identify_face(facearray):
    m = get_model()
    if m is not None:
        return m.predict(facearray)
    return None


def train_model():
    global knn_model
    faces = []
    labels = []
    userlist = os.listdir(FACES_DIR)
    for user in userlist:
        for imgname in os.listdir(f'{FACES_DIR}/{user}'):
            img = cv2.imread(f'{FACES_DIR}/{user}/{imgname}')
            if img is not None:
                resized_face = cv2.resize(img, (50, 50))
                faces.append(resized_face.ravel())
                labels.append(user)
    if len(faces) > 0:
        faces = np.array(faces)
        knn = KNeighborsClassifier(n_neighbors=5)
        knn.fit(faces, labels)
        joblib.dump(knn, 'static/face_recognition_model.pkl')
        knn_model = knn


def extract_attendance():
    """Get today's attendance records (StudentIDs that checked in)."""
    filepath = f'{ATTENDANCE_DIR}/Attendance-{datetoday}.csv'
    df = pd.read_csv(filepath, dtype=str).fillna('')
    # Handle both old and new format gracefully
    if 'StudentID' not in df.columns:
        if 'Roll' in df.columns:
            df['StudentID'] = df['Roll']
        else:
            df['StudentID'] = ''
    if 'Time' not in df.columns:
        df['Time'] = ''
    return df[['StudentID', 'Time']]


def get_full_attendance():
    """
    Build the full attendance view: ALL students with Attended/Unattended status.
    Returns a list of dicts with student info + status + time.
    """
    students = load_students()
    attendance = extract_attendance()

    attended_ids = set(attendance['StudentID'].astype(str).tolist()) if len(attendance) > 0 else set()
    # Build a time lookup
    time_lookup = {}
    if len(attendance) > 0:
        for _, row in attendance.iterrows():
            time_lookup[str(row['StudentID'])] = row['Time']

    result = []
    for _, student in students.iterrows():
        sid = str(student['StudentID'])
        full_name = ' '.join(filter(None, [
            str(student.get('FirstName', '')),
            str(student.get('MiddleName', '')),
            str(student.get('LastName', ''))
        ])).strip()

        status = 'Attended' if sid in attended_ids else 'Unattended'
        time_val = time_lookup.get(sid, '')

        result.append({
            'StudentID': sid,
            'FullName': full_name,
            'FirstName': student.get('FirstName', ''),
            'MiddleName': student.get('MiddleName', ''),
            'LastName': student.get('LastName', ''),
            'Age': student.get('Age', ''),
            'Gender': student.get('Gender', ''),
            'Class': student.get('Class', ''),
            'Section': student.get('Section', ''),
            'Status': status,
            'Time': time_val,
        })

    return result


def add_attendance(folder_name):
    """
    Record attendance for a student identified by folder name.
    Returns: ('added', student_info), ('exists', student_info), or ('error', None)
    """
    try:
        student = get_student_by_folder(folder_name)
        if student is None:
            return 'error', None

        student_id = str(student['StudentID'])
        current_time = datetime.now().strftime("%H:%M:%S")

        df = pd.read_csv(f'{ATTENDANCE_DIR}/Attendance-{datetoday}.csv', dtype=str)
        if student_id not in df['StudentID'].astype(str).tolist():
            with open(f'{ATTENDANCE_DIR}/Attendance-{datetoday}.csv', 'a') as f:
                f.write(f'\n{student_id},{current_time}')
            return 'added', student
        else:
            return 'exists', student
    except Exception as e:
        print(f'Error adding attendance: {e}')
        return 'error', None


def getallusers():
    """Get all users from the student database."""
    df = load_students()
    return df


def deletefolder(duser):
    if os.path.isdir(duser):
        pics = os.listdir(duser)
        for i in pics:
            os.remove(duser + '/' + i)
        os.rmdir(duser)


# ==================== ROUTES ====================

webcams_cache = None
webcams_cache_time = 0

def detect_webcams():
    """Detect available webcams by probing indices once and caching."""
    global webcams_cache, webcams_cache_time
    if webcams_cache is not None and time.time() - webcams_cache_time < 30:
        return webcams_cache

    available = []
    # Check /dev/video* on Linux for additional info
    video_devices = sorted(glob.glob('/dev/video*'))
    max_index = max(3, len(video_devices) if video_devices else 3)

    for i in range(max_index):
        cap = cv2.VideoCapture(i)
        if cap is not None and cap.isOpened():
            ret, _ = cap.read()
            cap.release()
            if ret:
                # Try to find matching /dev/video device
                device_path = f'/dev/video{i}' if f'/dev/video{i}' in video_devices else ''
                available.append({
                    'index': i,
                    'label': f'Camera {i}' + (f' ({device_path})' if device_path else ''),
                    'available': True
                })
        else:
            if cap is not None:
                cap.release()
    
    webcams_cache = available
    webcams_cache_time = time.time()
    return available


def safe_release_camera(cap):
    """Safely release camera and destroy OpenCV windows."""
    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()
    # Flush the GUI event loop multiple times to ensure cleanup
    for _ in range(5):
        cv2.waitKey(1)
    time.sleep(0.3)


@app.route('/')
def landing():
    return render_template('landing.html')


@app.route('/api/webcams')
def api_webcams():
    """API endpoint to detect available webcams."""
    webcams = detect_webcams()
    return jsonify(webcams)


@app.route('/dashboard')
def home():
    attendance_data = get_full_attendance()
    attended_count = sum(1 for r in attendance_data if r['Status'] == 'Attended')
    total_count = len(attendance_data)
    return render_template('home.html',
                           attendance_data=attendance_data,
                           attended_count=attended_count,
                           total_count=total_count,
                           totalreg=totalreg(),
                           datetoday2=datetoday2)


@app.route('/listusers')
def listusers():
    students = load_students()
    student_list = students.to_dict('records')
    return render_template('listusers.html',
                           students=student_list,
                           totalreg=totalreg(),
                           datetoday2=datetoday2)


@app.route('/deleteuser', methods=['GET'])
def deleteuser():
    global knn_model
    duser = request.args.get('user')

    # Remove from students.csv
    df = load_students()
    student_row = df[df['FolderName'] == duser]
    df = df[df['FolderName'] != duser]
    df.to_csv(STUDENTS_CSV, index=False)

    # Remove face folder
    deletefolder(f'{FACES_DIR}/{duser}')

    # Retrain if faces remain
    if os.listdir(FACES_DIR) == []:
        if os.path.exists('static/face_recognition_model.pkl'):
            os.remove('static/face_recognition_model.pkl')
            knn_model = None
    else:
        try:
            train_model()
        except:
            pass

    return redirect(url_for('listusers'))


@app.route('/start', methods=['GET'])
def start():
    if 'face_recognition_model.pkl' not in os.listdir('static'):
        attendance_data = get_full_attendance()
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=0,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess='There is no trained model. Please add a new face to continue.')

    cam_input = request.args.get('camindex', default='0', type=str)
    if cam_input.isdigit():
        camindex = int(cam_input)
    else:
        camindex = cam_input

    cap = cv2.VideoCapture(camindex)
    if not cap.isOpened():
        if cap is not None:
            cap.release()
        attendance_data = get_full_attendance()
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=0,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess=f'Webcam ({camindex}) is not available. Please select a different camera or check your connection.')

    mess = ''
    try:
        ret = True
        while ret:
            ret, frame = cap.read()
            if not ret or frame is None:
                break

            faces = extract_faces(frame)
            if len(faces) > 0:
                (x, y, w, h) = faces[0]
                cv2.rectangle(frame, (x, y), (x+w, y+h), (86, 32, 251), 2)
                cv2.rectangle(frame, (x, y), (x+w, y-40), (86, 32, 251), -1)
                face = cv2.resize(frame[y:y+h, x:x+w], (50, 50))
                identified_folder = identify_face(face.reshape(1, -1))
                if identified_folder is not None:
                    identified_folder = identified_folder[0]
                    result, student = add_attendance(identified_folder)
                else:
                    identified_folder = 'Unknown'
                    result, student = 'error', None

                if student:
                    display_name = f"{student['FirstName']} {student['LastName']}".strip()
                else:
                    display_name = identified_folder

                if result == 'added':
                    cv2.putText(frame, f'{display_name} - Attendance Recorded!', (x+5, y-5),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                    mess = f'Attendance recorded for {display_name}!'
                elif result == 'exists':
                    cv2.putText(frame, f'{display_name} - Already Recorded', (x+5, y-5),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
                    mess = f'{display_name} already has attendance recorded today.'
                else:
                    cv2.putText(frame, f'{identified_folder}', (x+5, y-5),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

                cv2.imshow('Attendance', frame)
                cv2.waitKey(3000)
                break
            else:
                cv2.putText(frame, 'Looking for face... (Press ESC to cancel)', (20, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                cv2.imshow('Attendance', frame)

            if cv2.waitKey(1) == 27:
                break
    finally:
        safe_release_camera(cap)

    attendance_data = get_full_attendance()
    attended_count = sum(1 for r in attendance_data if r['Status'] == 'Attended')
    return render_template('home.html',
                           attendance_data=attendance_data,
                           attended_count=attended_count,
                           total_count=len(attendance_data),
                           totalreg=totalreg(),
                           datetoday2=datetoday2,
                           mess=mess if mess else None)


@app.route('/add', methods=['GET', 'POST'])
def add():
    # Collect form fields
    firstname = request.form.get('firstname', '').strip()
    middlename = request.form.get('middlename', '').strip()
    lastname = request.form.get('lastname', '').strip()
    age = request.form.get('age', '').strip()
    gender = request.form.get('gender', '').strip()
    student_class = request.form.get('student_class', '').strip()
    section = request.form.get('section', '').strip()
    student_id = request.form.get('studentid', '').strip()

    cam_input = request.form.get('camindex', default='0', type=str)
    if cam_input.isdigit():
        camindex = int(cam_input)
    else:
        camindex = cam_input

    # Check if student ID already exists
    df = load_students()
    if student_id in df['StudentID'].astype(str).tolist():
        attendance_data = get_full_attendance()
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=0,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess=f'Student ID {student_id} already exists! Please use a different ID.')

    # Folder name format: FirstName_StudentID
    folder_name = f'{firstname}_{student_id}'
    userimagefolder = f'{FACES_DIR}/{folder_name}'

    cap = cv2.VideoCapture(camindex)
    if not cap.isOpened():
        if cap is not None:
            cap.release()
        attendance_data = get_full_attendance()
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=0,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess=f'Webcam ({camindex}) is not available. Please select a different camera or check your connection.')

    if not os.path.isdir(userimagefolder):
        os.makedirs(userimagefolder)

    i = 0
    frame_count = 0

    try:
        while 1:
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            faces = extract_faces(frame)

            if len(faces) > 0:
                (x, y, w, h) = faces[0]
                cv2.rectangle(frame, (x, y), (x+w, y+h), (255, 0, 20), 2)
                cv2.putText(frame, f'Face Captured: {i}/{nimgs}', (30, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 20), 2, cv2.LINE_AA)
                if frame_count % 5 == 0:
                    name = f'{firstname}_{i}.jpg'
                    cv2.imwrite(f'{userimagefolder}/{name}', frame[y:y+h, x:x+w])
                    i += 1
                frame_count += 1
            else:
                cv2.putText(frame, 'No face detected - show your face to camera', (20, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                cv2.putText(frame, f'Face Captured: {i}/{nimgs}', (20, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

            if i >= nimgs:
                break
            cv2.imshow('Adding new User', frame)
            if cv2.waitKey(1) == 27:
                break
    finally:
        safe_release_camera(cap)

    if i >= nimgs:
        # Save student to database
        student_data = {
            'StudentID': student_id,
            'FirstName': firstname,
            'MiddleName': middlename,
            'LastName': lastname,
            'Age': age,
            'Gender': gender,
            'Class': student_class,
            'Section': section,
            'FolderName': folder_name,
            'RegisteredDate': date.today().strftime("%Y-%m-%d")
        }
        save_student(student_data)

        print('Training Model')
        train_model()

        attendance_data = get_full_attendance()
        attended_count = sum(1 for r in attendance_data if r['Status'] == 'Attended')
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=attended_count,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess=f'Student {firstname} {lastname} (ID: {student_id}) registered successfully!')
    else:
        if os.path.isdir(userimagefolder):
            deletefolder(userimagefolder)
        attendance_data = get_full_attendance()
        return render_template('home.html',
                               attendance_data=attendance_data,
                               attended_count=0,
                               total_count=len(attendance_data),
                               totalreg=totalreg(),
                               datetoday2=datetoday2,
                               mess='Not enough face images captured. Please try again and keep your face visible.')


if __name__ == '__main__':
    app.run(debug=True)
