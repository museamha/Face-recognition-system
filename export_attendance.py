"""
Export Attendance to Excel — Full Student Roster with Attended/Unattended Status

Usage:
  python export_attendance.py              # Export today's attendance report
  python export_attendance.py 05_14_26     # Export a specific date (MM_DD_YY)
  python export_attendance.py all          # Export ALL dates into separate Excel files + combined workbook
"""

import os
import sys
import pandas as pd
from datetime import date


ATTENDANCE_DIR = 'Attendance'
EXPORT_DIR = 'Attendance_Excel'
STUDENTS_CSV = 'static/students.csv'


def get_today_tag():
    return date.today().strftime("%m_%d_%y")


def load_students():
    """Load the full student database."""
    if os.path.exists(STUDENTS_CSV):
        return pd.read_csv(STUDENTS_CSV, dtype=str).fillna('')
    return pd.DataFrame(columns=[
        'StudentID', 'FirstName', 'MiddleName', 'LastName',
        'Age', 'Gender', 'Class', 'Section', 'FolderName', 'RegisteredDate'
    ])


def build_report(date_tag):
    """
    Build a full attendance report for a given date.
    Lists ALL students with their info and Attended/Unattended status.
    """
    students = load_students()
    csv_path = os.path.join(ATTENDANCE_DIR, f'Attendance-{date_tag}.csv')

    # Load attendance for that date
    if os.path.exists(csv_path):
        attendance = pd.read_csv(csv_path, dtype=str).fillna('')
        attended_ids = set(attendance['StudentID'].astype(str).tolist())
        time_lookup = dict(zip(
            attendance['StudentID'].astype(str),
            attendance['Time']
        ))
    else:
        attended_ids = set()
        time_lookup = {}

    # Build the report rows
    rows = []
    for _, student in students.iterrows():
        sid = str(student['StudentID'])
        full_name = ' '.join(filter(None, [
            str(student.get('FirstName', '')),
            str(student.get('MiddleName', '')),
            str(student.get('LastName', ''))
        ])).strip()

        status = 'Attended' if sid in attended_ids else 'Unattended'
        time_val = time_lookup.get(sid, '')

        rows.append({
            'Student ID': sid,
            'Full Name': full_name,
            'First Name': student.get('FirstName', ''),
            'Middle Name': student.get('MiddleName', ''),
            'Last Name': student.get('LastName', ''),
            'Age': student.get('Age', ''),
            'Gender': student.get('Gender', ''),
            'Class': student.get('Class', ''),
            'Section': student.get('Section', ''),
            'Status': status,
            'Time': time_val,
        })

    return pd.DataFrame(rows)


def export_to_excel(df, excel_path, date_tag):
    """Write a styled DataFrame to an Excel file."""
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

    with pd.ExcelWriter(excel_path, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Attendance')
        worksheet = writer.sheets['Attendance']

        # Column widths
        for col_idx, col in enumerate(df.columns, 1):
            if len(df) > 0:
                max_len = max(df[col].astype(str).map(len).max(), len(col)) + 4
            else:
                max_len = len(col) + 4
            col_letter = chr(64 + col_idx) if col_idx <= 26 else None
            if col_letter:
                worksheet.column_dimensions[col_letter].width = max_len

        # Header styling
        header_font = Font(bold=True, color='FFFFFF', size=12)
        header_fill = PatternFill(start_color='0B4C61', end_color='0B4C61', fill_type='solid')
        header_align = Alignment(horizontal='center', vertical='center')
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        for cell in worksheet[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = thin_border

        # Data row styling
        attended_fill = PatternFill(start_color='E8F5E9', end_color='E8F5E9', fill_type='solid')
        unattended_fill = PatternFill(start_color='FFEBEE', end_color='FFEBEE', fill_type='solid')
        data_align = Alignment(horizontal='center', vertical='center')

        status_col_idx = list(df.columns).index('Status') + 1  # 1-indexed

        for row_idx in range(2, len(df) + 2):
            status_cell = worksheet.cell(row=row_idx, column=status_col_idx)
            row_fill = attended_fill if status_cell.value == 'Attended' else unattended_fill

            for col_idx in range(1, len(df.columns) + 1):
                cell = worksheet.cell(row=row_idx, column=col_idx)
                cell.alignment = data_align
                cell.border = thin_border
                cell.fill = row_fill

            # Color the status text
            if status_cell.value == 'Attended':
                status_cell.font = Font(bold=True, color='2E7D32')
            else:
                status_cell.font = Font(bold=True, color='C62828')

    # Summary
    attended = len(df[df['Status'] == 'Attended']) if len(df) > 0 else 0
    total = len(df)
    print(f"  ✅ Exported: {excel_path}")
    print(f"     📊 {attended}/{total} attended ({total - attended} absent)")


def export_single(date_tag):
    """Export a single day's report."""
    students = load_students()
    if len(students) == 0:
        print("  ❌ No students in database (static/students.csv).")
        return False

    df = build_report(date_tag)
    os.makedirs(EXPORT_DIR, exist_ok=True)
    excel_path = os.path.join(EXPORT_DIR, f'Attendance-{date_tag}.xlsx')
    export_to_excel(df, excel_path, date_tag)
    return True


def export_all():
    """Export every day's attendance into individual Excel files + combined workbook."""
    students = load_students()
    if len(students) == 0:
        print("  ❌ No students in database.")
        return

    csv_files = [f for f in os.listdir(ATTENDANCE_DIR) if f.endswith('.csv')]
    if not csv_files:
        print("  ❌ No attendance CSV files found.")
        return

    os.makedirs(EXPORT_DIR, exist_ok=True)
    print(f"  Found {len(csv_files)} attendance file(s):\n")

    all_reports = {}
    for csv_file in sorted(csv_files):
        date_tag = csv_file.replace('Attendance-', '').replace('.csv', '')
        df = build_report(date_tag)
        excel_path = os.path.join(EXPORT_DIR, f'Attendance-{date_tag}.xlsx')
        export_to_excel(df, excel_path, date_tag)
        all_reports[date_tag] = df
        print()

    # Combined workbook
    combined_path = os.path.join(EXPORT_DIR, 'Attendance-Combined.xlsx')
    with pd.ExcelWriter(combined_path, engine='openpyxl') as writer:
        for date_tag, df in all_reports.items():
            sheet_name = date_tag[:31]
            df.to_excel(writer, index=False, sheet_name=sheet_name)

    print(f"  📊 Combined workbook: {combined_path}")


def main():
    print("\n" + "=" * 55)
    print("  Attendance → Excel Report Generator")
    print("=" * 55 + "\n")

    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg.lower() == 'all':
            export_all()
        else:
            export_single(arg)
    else:
        today = get_today_tag()
        print(f"  Exporting today's report ({today})...\n")
        export_single(today)

    print("\n" + "=" * 55 + "\n")


if __name__ == '__main__':
    main()
