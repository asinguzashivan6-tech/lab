"""Create tables and load demo data. Run: py seed.py"""
from datetime import date, datetime, timedelta
from app import app
from models import (
    db, User, Patient, Test, Order, OrderItem, Sample, Result,
    Bill, Payment, StockItem, Consultation,
)

with app.app_context():
    db.create_all()

    if User.query.first():
        print("Demo data already exists — nothing added.")
        raise SystemExit(0)

    # Users (one login per role)
    accounts = [
        ("admin", "admin123", "Amina Okello", "admin"),
        ("reception", "reception123", "Grace Njoroge", "receptionist"),
        ("tech", "tech123", "Peter Mwangi", "technician"),
        ("senior", "senior123", "Dr. Sarah Kariuki", "senior"),
        ("doctor", "doctor123", "Dr. James Otieno", "doctor"),
    ]
    users = {}
    for username, pw, name, role in accounts:
        u = User(username=username, full_name=name, role=role)
        u.set_password(pw)
        db.session.add(u)
        users[username] = u

    # Test catalogue with normal ranges and critical thresholds
    tests = {}
    catalogue = [
        ("HB", "Haemoglobin (Hb)", "Blood (EDTA)", 800, "g/dL", "12.0-16.0", 7.0, 20.0, 4),
        ("GLU", "Blood Glucose (Random)", "Blood (Fluoride)", 600, "mg/dL", "70-140", 45.0, 400.0, 2),
        ("WBC", "White Blood Cell Count", "Blood (EDTA)", 900, "cells/uL", "4.0-11.0", 2.0, 30.0, 6),
        ("MP", "Malaria Parasite (RDT)", "Blood (EDTA)", 1000, "", "Negative", None, None, 2),
        ("HIV", "HIV Rapid Test (with consent)", "Blood (Serum)", 1200, "", "Negative", None, None, 4),
        ("LFT", "Liver Function Tests", "Blood (Serum)", 2500, "", "See panel", None, None, 24),
        ("RFT", "Renal Function Tests", "Blood (Serum)", 2500, "", "See panel", None, None, 24),
        ("URIN", "Urinalysis", "Urine", 500, "", "See panel", None, None, 4),
    ]
    for code, name, stype, price, unit, rng, clow, chigh, tat in catalogue:
        t = Test(code=code, name=name, sample_type=stype, price=price, unit=unit,
                 normal_range=rng, critical_low=clow, critical_high=chigh, turnaround_hours=tat)
        db.session.add(t)
        tests[code] = t

    # Patients
    p1 = Patient(patient_no="PAT-2026-0001", first_name="Mary", last_name="Wanjiku",
                 sex="Female", dob=date(1988, 4, 12), phone="0712 345 678",
                 address="Kilimani, Nairobi", next_of_kin="Joseph Wanjiku", next_of_kin_phone="0722 111 222")
    p2 = Patient(patient_no="PAT-2026-0002", first_name="David", last_name="Kiprop",
                 sex="Male", dob=date(1975, 9, 3), phone="0733 987 654",
                 address="Westlands, Nairobi", next_of_kin="Agnes Kiprop", next_of_kin_phone="0700 555 444")
    p3 = Patient(patient_no="PAT-2026-0003", first_name="Aisha", last_name="Mohamed",
                 sex="Female", dob=date(1996, 1, 20), phone="0790 222 333",
                 address="Eastleigh, Nairobi", next_of_kin="Hassan Mohamed", next_of_kin_phone="0711 888 999")
    db.session.add_all([p1, p2, p3])
    db.session.flush()  # assign IDs to users, tests and patients before linking orders
    uid = {k: v.id for k, v in users.items()}

    # Stock items (one expired, one low)
    db.session.add_all([
        StockItem(name="EDTA tubes (purple)", quantity=180, reorder_level=50, unit="tubes", expiry_date=date(2027, 6, 30)),
        StockItem(name="Fluoride tubes (grey)", quantity=8, reorder_level=30, unit="tubes", expiry_date=date(2027, 3, 15)),
        StockItem(name="Malaria RDT kits", quantity=45, reorder_level=20, unit="kits", expiry_date=date(2026, 12, 20)),
        StockItem(name="HIV rapid test kits", quantity=60, reorder_level=25, unit="kits", expiry_date=date(2027, 9, 1)),
        StockItem(name="Serum separator tubes", quantity=120, reorder_level=40, unit="tubes", expiry_date=date(2026, 11, 10)),
    ])

    # ---- Order 1: Mary, pay before, approved results + doctor note ----
    o1 = Order(order_no="ORD-2026-0001", patient=p1, created_by=users["reception"].id,
               requested_by="Dr. J. Otieno", consent=True, consent_type="General", payment_mode="pay_before",
               order_date=datetime.now() - timedelta(days=2))
    db.session.add(o1)
    for code in ["HB", "GLU", "MP"]:
        t = tests[code]
        it = OrderItem(order=o1, test=t, price_at_order=t.price)
        s = Sample(sample_no=f"S-{code}-0001", item=it, sample_type=t.sample_type,
                   collected_at=o1.order_date + timedelta(minutes=15),
                   collected_by=uid["tech"], status="approved")
        vals = {"HB": ("11.2", "abnormal", "Mild anaemia"),
                "GLU": ("98", "normal", ""),
                "MP": ("Negative", "normal", "")}
        r = Result(sample=s, value=vals[code][0], flag=vals[code][1], comment=vals[code][2],
                   entered_by=uid["tech"], entered_at=o1.order_date + timedelta(hours=2),
                   approved_by=uid["senior"], approved_at=o1.order_date + timedelta(hours=3), locked=True)
        db.session.add(r)
    b1 = Bill(order=o1, total=800 + 600 + 1000, amount_paid=2400, balance=0, status="paid")
    db.session.add(b1)
    db.session.add(Payment(bill=b1, amount=2400, method="Mobile Money", receipt_no="RCP-2026-0001",
                           received_by=uid["reception"], paid_at=o1.order_date))
    db.session.add(Consultation(order=o1, doctor=users["doctor"],
                                interpretation="Mild anaemia (Hb 11.2 g/dL). Glucose normal; malaria negative.",
                                advice="Iron-rich diet and oral iron supplementation; review in 4 weeks.",
                                referral="None"))

    # ---- Order 2: David, PAY AFTER with unpaid balance + CRITICAL result ----
    o2 = Order(order_no="ORD-2026-0002", patient=p2, created_by=users["reception"].id,
               requested_by="Walk-in", consent=True, consent_type="General", payment_mode="pay_after",
               order_date=datetime.now() - timedelta(days=30), notes="Referring clinic: Kangemi Health Centre")
    db.session.add(o2)
    for code in ["HB", "GLU"]:
        t = tests[code]
        it = OrderItem(order=o2, test=t, price_at_order=t.price)
        s = Sample(sample_no=f"S-{code}-0002", item=it, sample_type=t.sample_type,
                   collected_at=o2.order_date + timedelta(minutes=10),
                   collected_by=uid["tech"], status="approved")
        r = Result(sample=s, value="38" if code == "GLU" else "8.4",
                   flag="critical" if code == "GLU" else "normal",
                   comment="CRITICAL LOW — patient phoned and advised to report immediately" if code == "GLU" else "",
                   entered_by=uid["tech"], entered_at=o2.order_date + timedelta(hours=1),
                   approved_by=uid["senior"], approved_at=o2.order_date + timedelta(hours=1, minutes=30), locked=True)
        db.session.add(r)
    b2 = Bill(order=o2, total=800 + 600, amount_paid=400, balance=1000, status="partly_paid", deposit_required=400)
    db.session.add(b2)
    db.session.add(Payment(bill=b2, amount=400, method="Cash", receipt_no="RCP-2026-0002",
                           received_by=uid["reception"], paid_at=o2.order_date))

    # ---- Order 3: Aisha, pay before deposit, HIV consent + pending samples ----
    o3 = Order(order_no="ORD-2026-0003", patient=p3, created_by=users["reception"].id,
               requested_by="Dr. J. Otieno", consent=True, consent_type="HIV Counselling",
               payment_mode="pay_before", order_date=datetime.now() - timedelta(hours=3))
    db.session.add(o3)
    for code in ["HIV", "WBC"]:
        t = tests[code]
        it = OrderItem(order=o3, test=t, price_at_order=t.price)
        s = Sample(sample_no=f"S-{code}-0003", item=it, sample_type=t.sample_type,
                   collected_at=o3.order_date + timedelta(minutes=20) if code == "HIV" else None,
                   collected_by=uid["tech"] if code == "HIV" else None,
                   status="collected" if code == "HIV" else "ordered")
        db.session.add(s)
    b3 = Bill(order=o3, total=1200 + 900, amount_paid=2100, balance=0, status="paid", deposit_required=2100)
    db.session.add(b3)
    db.session.add(Payment(bill=b3, amount=2100, method="Cash", receipt_no="RCP-2026-0003",
                           received_by=uid["reception"], paid_at=o3.order_date))

    db.session.commit()
    print("Demo data created.")
    print("Logins: admin/admin123 | reception/reception123 | tech/tech123 | senior/senior123 | doctor/doctor123")
