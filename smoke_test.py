"""End-to-end smoke test using made-up data on a copy of the demo database.
Run: py seed.py  (first time), then  py smoke_test.py
"""
import os
import shutil

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "instance", "lab.db")
DST = os.path.join(BASE, "smoke_test.db")
if not os.path.exists(SRC):
    raise SystemExit("Run `py seed.py` first to create the demo database.")
shutil.copyfile(SRC, DST)
os.environ["DATABASE_URL"] = "sqlite:///" + DST.replace("\\", "/")

from app import app
from models import db, User, Patient, Order, Sample, Result, Bill, ResultAudit

app.config["TESTING"] = True
ctx = app.app_context()
ctx.push()
client = app.test_client()


def login(username, password):
    r = client.post("/login", data={"username": username, "password": password}, follow_redirects=True)
    assert r.status_code == 200, f"Login failed for {username}"
    assert b"Dashboard" in r.data or b"dashboard" in r.data.lower(), f"Dashboard missing for {username}"


# 1. Every role can open its pages without errors
pages = {
    "admin": ["/", "/patients", "/orders", "/samples", "/results/view", "/billing",
              "/reports", "/tests", "/stock", "/users"],
    "reception": ["/", "/patients", "/patients/new", "/orders", "/orders/new", "/billing"],
    "tech": ["/", "/patients", "/orders", "/samples", "/results/entry"],
    "senior": ["/", "/patients", "/orders", "/samples", "/results/entry", "/approvals",
               "/results/view", "/reports"],
    "doctor": ["/", "/patients", "/orders", "/results/view", "/reports"],
}
for user, urls in pages.items():
    client.get("/logout")
    login(user, user + "123")
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, f"{user} GET {url} -> {r.status_code}"
    print(f"[OK] Pages for {user}: {len(urls)}")

# 2. Reception: register patient + create order with payment
client.get("/logout")
login("reception", "reception123")
r = client.post("/patients/new", data={
    "first_name": "Test", "last_name": "Patient", "sex": "Female",
    "dob": "1990-05-05", "phone": "0700 000 001",
    "address": "Test Town", "next_of_kin": "Test Kin", "next_of_kin_phone": "0700 000 002",
}, follow_redirects=True)
assert r.status_code == 200 and b"Test Patient" in r.data
new_patient = db.session.scalars(db.select(Patient).where(Patient.first_name == "Test")).first()
assert new_patient is not None

hb_id = db.session.execute(db.text("SELECT id FROM tests WHERE code='HB'")).scalar()
r = client.post("/orders/new", data={
    "patient_id": str(new_patient.id), "test_ids": [str(hb_id)],
    "consent": "yes", "consent_type": "General", "payment_mode": "pay_before",
    "amount_paid": "800", "method": "Cash", "requested_by": "Walk-in",
}, follow_redirects=True)
assert r.status_code == 200 and b"ORD-" in r.data
order = db.session.scalars(db.select(Order).where(Order.patient_id == new_patient.id)).first()
assert order.bill.status == "paid" and len(order.items) == 1
assert b"Code 39" not in r.data  # barcode is SVG, not text
assert b"<svg" in r.data
print("[OK] Registration, order, bill, payment, receipt & barcode label")

# 3. Technician: identity check + collect + enter critical result
client.get("/logout")
login("tech", "tech123")
sample = order.items[0].sample
r = client.post("/samples", data={
    "sample_id": sample.id, "action": "collect",
    "id_check": f"{new_patient.patient_no} {new_patient.first_name}",
}, follow_redirects=True)
assert b"collected and labelled" in r.data
r = client.post("/results/entry", data={
    "sample_id": sample.id, "value": "6.5", "flag": "", "comment": "Critical - called doctor",
}, follow_redirects=True)
assert b"CRITICAL" in r.data
db.session.refresh(sample)
assert sample.result.flag == "critical"
print("[OK] Sample identity check, collection and auto critical flag")

# 4. Senior: approve, then correct with audit
client.get("/logout")
login("senior", "senior123")
r = client.post("/approvals", data={"result_id": sample.result.id, "action": "approve"}, follow_redirects=True)
assert b"approved and locked" in r.data
r = client.post("/approvals", data={
    "result_id": sample.result.id, "action": "correct",
    "new_value": "6.8", "reason": "Repeat analyser check",
}, follow_redirects=True)
assert b"Correction saved" in r.data
db.session.refresh(sample.result)
assert sample.result.version == 2 and sample.result.locked is True
assert db.session.scalar(db.select(ResultAudit).where(ResultAudit.result_id == sample.result.id)) is not None
print("[OK] Approval lock and audited correction")

# 5. Critical result slip prints even when bill has a balance (pay-after order)
debt_order = db.session.scalars(db.select(Order).where(Order.payment_mode == "pay_after")).first()
r = client.get(f"/print/results/{debt_order.id}")
assert r.status_code == 200 and b"Laboratory Test Report" in r.data
print("[OK] Critical/unpaid result release rule")

# 6. Doctor: interpretation & advice
client.get("/logout")
login("doctor", "doctor123")
r = client.post(f"/orders/{debt_order.id}/consultation", data={
    "interpretation": "Hypoglycaemia", "advice": "Immediate glucose and review", "referral": "Medical ward",
}, follow_redirects=True)
assert b"Interpretation and advice saved" in r.data
print("[OK] Doctor interpretation, advice and referral")

# 7. Admin: tests, stock, users, reports
client.get("/logout")
login("admin", "admin123")
for url in ["/reports?period=day", "/reports?period=month", "/reports?period=all", "/tests", "/stock", "/users"]:
    assert client.get(url).status_code == 200
print("[OK] Admin reports and management pages")

# 8. Role privacy: reception cannot view result values
client.get("/logout")
login("reception", "reception123")
assert client.get("/results/view").status_code == 302
print("[OK] Role-based access control")

ctx.pop()
print("\nALL SMOKE TESTS PASSED")
