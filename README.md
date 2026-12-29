# LabCare — Independent Laboratory Management System (Working Sample)

A runnable web sample based on your plan: patient registration, test ordering, consent,
pay-before / pay-after billing, sample labelling with Code 39 barcodes, result entry with
automatic critical/abnormal flags, senior approval lock + audited corrections, doctor
interpretation, receipts, result slips, stock alerts, and reports.

## Quick start (Windows)

```powershell
cd "C:\Users\Dell\Documents\Default Project\lab-system"
py -m pip install -r requirements.txt
py seed.py          # creates the database with demo data (first time only)
py app.py           # open http://127.0.0.1:5000
```

To verify the whole workflow automatically: `py smoke_test.py` (runs on a copy of the database).

### Demo logins

| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `admin123` |
| Receptionist | `reception` | `reception123` |
| Lab technician | `tech` | `tech123` |
| Senior technician | `senior` | `senior123` |
| Doctor / clinical officer | `doctor` | `doctor123` |

Change all demo passwords before real use.

## Technology used

- **Python 3.12+** with **Flask** + **Flask-Login** + **SQLAlchemy / Flask-SQLAlchemy**
- **SQLite** (`instance/lab.db`) for zero-setup demo; **MySQL 8 / MariaDB** for production
- **HTML5 + CSS3 + Jinja2 templates + vanilla JavaScript** (no internet/CDN needed — works on an offline local network)
- **Code 39 SVG barcodes** generated in Python (no external barcode library required)

## Project files

| File | Purpose |
|---|---|
| `app.py` | Routes, business rules, barcode generator |
| `models.py` | Database tables (users, patients, tests, orders, samples, results, audits, bills, payments, stock, consultations) |
| `seed.py` | Creates tables and demo data |
| `smoke_test.py` | Automated end-to-end check |
| `templates/*.html` | All screens and print views |
| `static/style.css` | Styling + print rules |
| `requirements.txt` | Python packages |

## Switching to MySQL (production)

1. Install the driver: `py -m pip install PyMySQL`
2. Create the database in MySQL:
   ```sql
   CREATE DATABASE labdb CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'labuser'@'%' IDENTIFIED BY 'strong-password';
   GRANT ALL PRIVILEGES ON labdb.* TO 'labuser'@'%';
   ```
3. Set environment variables before starting:
   ```powershell
   $env:DATABASE_URL = "mysql+pymysql://labuser:strong-password@127.0.0.1:3306/labdb"
   $env:SECRET_KEY = "a-long-random-secret"
   py seed.py
   py app.py
   ```
4. For other computers on the local network, run `py app.py` on the server PC and open `http://<server-ip>:5000` from reception/lab PCs (allow port 5000 in Windows Firewall).
5. For real deployment use **Waitress** instead of Flask's development server:
   ```powershell
   py -m pip install waitress
   py -c "from app import app; from waitress import serve; serve(app, host='0.0.0.0', port=5000)"
   ```

## Daily backup (Windows Task Scheduler)

```powershell
mysqldump -u labuser -pstrong-password labdb > D:\LabBackup\lab-%DATE:~-4,4%%DATE:~-10,2%%DATE:~-7,2%.sql
```
Copy the backup file to an external drive kept away from the main computer.

## Rules enforced in this sample

- Two-identifier check (patient number + first name) before sample collection and labelling.
- Consent must be recorded before an order is created; HIV tests use "HIV Counselling" consent type.
- Expensive tests (≥ 2,000) on pay-before orders require a deposit of at least 1,000.
- Debt alert banner when a patient with an unpaid balance returns.
- **Critical results are never blocked by unpaid bills**; result printing ignores payment status.
- Senior approval locks the result; later corrections require a reason and are stored in `result_audits` with who/when/old/new values.
- Role-based access: reception cannot see result values; only senior technicians approve or correct results; only doctors record clinical interpretation.

*Disclaimer: This system records and reports test results. It does not diagnose by itself; a qualified health worker does that.*
