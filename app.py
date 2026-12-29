"""Independent Laboratory Management System — runnable sample.

Run:
    py seed.py          (first time: creates database + demo data)
    py app.py           (then open http://127.0.0.1:5000)

Production note: set DATABASE_URL to a MySQL connection string, e.g.
    mysql+pymysql://labuser:password@127.0.0.1:3306/labdb
and install PyMySQL to switch from the demo SQLite file to MySQL.
"""
import os
import re
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for, flash,
    session, jsonify, make_response,
)
from flask_login import LoginManager, login_user, logout_user, current_user, login_required
from models import (
    db, User, Patient, Test, Order, OrderItem, Sample, Result,
    ResultAudit, Bill, Payment, StockItem, Consultation,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-this-secret-key")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///lab.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


ROLE_LABELS = {
    "receptionist": "Receptionist",
    "technician": "Lab Technician",
    "senior": "Senior Technician",
    "doctor": "Doctor / Clinical Officer",
    "admin": "Administrator",
}


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                flash("You do not have permission to open that page.", "danger")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def next_code(prefix, model, column, width=4):
    """Generate the next sequential code, e.g. PAT-2026-0004."""
    year = date.today().year
    base = f"{prefix}-{year}-"
    numbers = []
    for value in db.session.scalars(db.select(column).where(column.like(base + "%"))):
        match = re.search(r"(\d+)$", value or "")
        if match:
            numbers.append(int(match.group(1)))
    n = max(numbers, default=0) + 1
    while True:
        code = f"{base}{n:0{width}d}"
        if db.session.scalar(db.select(model).where(column == code)) is None:
            return code
        n += 1


def money(amount):
    return f"{amount:,.0f}"


def parse_range(text):
    """Parse '12.0-16.0' or '70 - 140' into (low, high); returns (None, None) otherwise."""
    match = re.match(r"^\s*(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*$", text or "")
    if match:
        return float(match.group(1)), float(match.group(2))
    return None, None


def evaluate_flag(test, value_text, manual_flag=None):
    """Auto-flag critical/abnormal values; manual flag allows non-numeric tests."""
    if manual_flag in ("normal", "abnormal", "critical"):
        return manual_flag
    try:
        number = float(value_text)
    except (TypeError, ValueError):
        if (value_text or "").strip().lower() == "positive" and test.code == "HIV":
            return "critical"
        return "abnormal" if (value_text or "").strip().lower() not in ("negative", "normal", "no growth") else "normal"
    if test.critical_low is not None and number <= test.critical_low:
        return "critical"
    if test.critical_high is not None and number >= test.critical_high:
        return "critical"
    low, high = parse_range(test.normal_range)
    if low is not None and (number < low or number > high):
        return "abnormal"
    return "normal"


# --- Minimal Code 39 barcode as SVG (no internet or extra package needed) ---
CODE39 = {
    "0": "nnnwwnwnn", "1": "wnnwnnnnw", "2": "nnwwnnnnw", "3": "wnwwnnnnn",
    "4": "nnnwwnnnw", "5": "wnnwwnnnn", "6": "nnwwwnnnn", "7": "nnnwnnwnw",
    "8": "wnnwnnwnn", "9": "nnwwnnwnn", "A": "wnnnnwnnw", "B": "nnwnnwnnw",
    "C": "wnwnnwnnn", "D": "nnnnwwnnw", "E": "wnnnwwnnn", "F": "nnwnwwnnn",
    "G": "nnnnnwwnw", "H": "wnnnnwwnn", "I": "nnwnnwwnn", "J": "nnnnwwwnn",
    "K": "wnnnnnnww", "L": "nnwnnnnww", "M": "wnwnnnnwn", "N": "nnnnwnnww",
    "O": "wnnnwnnwn", "P": "nnwnwnnwn", "Q": "nnnnnnwww", "R": "wnnnnnwwn",
    "S": "nnwnnnwwn", "T": "nnnnwnwwn", "U": "wwnnnnnnw", "V": "nwwnnnnnw",
    "W": "wwwnnnnnn", "X": "nwnnwnnnw", "Y": "wwnnwnnnn", "Z": "nwwnwnnnn",
    "-": "nwnnnnwnw", "*": "nwnnwnwnn",
}


def barcode_svg(text):
    """Return inline SVG Code 39 barcode for sample labels and result slips."""
    pattern = "*" + text.upper().replace(" ", "-") + "*"
    x = 2
    bars = []
    for char in pattern:
        for i, bit in enumerate(CODE39.get(char, CODE39["-"])):
            if bit == "w":
                bars.append(f'<rect x="{x}" y="2" width="2" height="36"/>')
            x += 2
        x += 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{x + 4}" height="40" '
            f'viewBox="0 0 {x + 4} 40" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="white"/>{"".join(bars)}</svg>')


def debt_alerts(patient_id):
    return db.session.scalars(
        db.select(Bill).join(Order).where(Order.patient_id == patient_id, Bill.balance > 0)
    ).all()


@app.context_processor
def inject_context():
    def stock_alerts():
        return db.session.scalars(db.select(StockItem)).all()
    return {
        "role_labels": ROLE_LABELS,
        "money": money,
        "barcode_svg": barcode_svg,
        "stock_items_alert": [s for s in stock_alerts() if s.low or (s.expiry_date and s.expiry_date <= date.today() + timedelta(days=30))],
        "pending_approvals": db.session.scalar(db.select(db.func.count(Result.id)).where(Result.approved_by.is_(None))),
        "today": date.today(),
    }


# ------------------------------ Authentication ------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db.session.scalar(db.select(User).where(User.username == username))
        if user and user.active and user.check_password(password):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ------------------------------ Dashboard -----------------------------------
@app.route("/")
@login_required
def dashboard():
    pending_samples = db.session.scalar(db.select(db.func.count(Sample.id)).where(Sample.status.in_(["ordered", "collected", "testing"])))
    pending_results = db.session.scalar(db.select(db.func.count(Result.id)).where(Result.approved_by.is_(None)))
    unpaid = db.session.scalars(db.select(Bill).where(Bill.balance > 0)).all()
    total_debt = sum(b.balance for b in unpaid)
    critical = db.session.scalars(db.select(Result).where(Result.flag == "critical")).all()
    today_income = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Payment.amount), 0)).where(db.func.date(Payment.paid_at) == date.today())
    )
    return render_template(
        "dashboard.html",
        patients_count=db.session.scalar(db.select(db.func.count(Patient.id))),
        orders_count=db.session.scalar(db.select(db.func.count(Order.id))),
        pending_samples=pending_samples,
        pending_results=pending_results,
        unpaid_bills=unpaid,
        total_debt=total_debt,
        critical_results=critical,
        today_income=today_income,
        latest_orders=db.session.scalars(db.select(Order).order_by(Order.order_date.desc()).limit(10)).all(),
    )


# ------------------------------ Patients ------------------------------------
@app.route("/patients")
@login_required
def patients():
    q = request.args.get("q", "").strip()
    query = db.select(Patient).order_by(Patient.created_at.desc())
    if q:
        like = f"%{q}%"
        query = query.where(db.or_(Patient.first_name.ilike(like), Patient.last_name.ilike(like),
                                   Patient.patient_no.ilike(like), Patient.phone.ilike(like)))
    people = db.session.scalars(query.limit(100)).all()
    return render_template("patients.html", patients=people, q=q, debt_alerts=debt_alerts)


@app.route("/patients/new", methods=["GET", "POST"])
@role_required("receptionist", "admin")
def patient_new():
    if request.method == "POST":
        sex = request.form.get("sex", "")
        phone = request.form.get("phone", "").strip()
        first = request.form.get("first_name", "").strip()
        last = request.form.get("last_name", "").strip()
        if not first or not last or not phone or sex not in ("Male", "Female"):
            flash("Name, sex and phone number are required.", "danger")
            return render_template("patient_form.html")
        dob_raw = request.form.get("dob", "")
        try:
            dob = date.fromisoformat(dob_raw) if dob_raw else None
        except ValueError:
            dob = None
        p = Patient(
            patient_no=next_code("PAT", Patient, Patient.patient_no),
            first_name=first, last_name=last, sex=sex, dob=dob, phone=phone,
            address=request.form.get("address", "").strip(),
            next_of_kin=request.form.get("next_of_kin", "").strip(),
            next_of_kin_phone=request.form.get("next_of_kin_phone", "").strip(),
        )
        db.session.add(p)
        db.session.commit()
        flash(f"Patient registered: {p.full_name} ({p.patient_no})", "success")
        return redirect(url_for("order_new", patient_id=p.id))
    return render_template("patient_form.html")


# ------------------------------ Orders & Billing ----------------------------
@app.route("/orders")
@login_required
def orders():
    all_orders = db.session.scalars(db.select(Order).order_by(Order.order_date.desc()).limit(100)).all()
    return render_template("orders.html", orders=all_orders)


@app.route("/orders/new", methods=["GET", "POST"])
@role_required("receptionist", "admin")
def order_new():
    if request.method == "POST":
        patient = db.session.get(Patient, int(request.form.get("patient_id") or 0))
        test_ids = [int(t) for t in request.form.getlist("test_ids")]
        consent = request.form.get("consent") == "yes"
        consent_type = request.form.get("consent_type", "General")
        payment_mode = request.form.get("payment_mode", "pay_before")
        amount_paid = float(request.form.get("amount_paid") or 0)

        if not patient or not test_ids:
            flash("Select a patient and at least one test.", "danger")
            return redirect(url_for("order_new", patient_id=patient.id if patient else None))
        if not consent:
            flash("Patient consent must be recorded before ordering tests.", "danger")
            return redirect(url_for("order_new", patient_id=patient.id))

        chosen = db.session.scalars(db.select(Test).where(Test.id.in_(test_ids), Test.active.is_(True))).all()
        if not chosen:
            flash("Selected tests are not available.", "danger")
            return redirect(url_for("order_new", patient_id=patient.id))

        total = round(sum(t.price for t in chosen), 2)
        deposit = 0.0
        if payment_mode == "pay_before" and any(t.price >= 2000 for t in chosen) and amount_paid < total:
            deposit = 1000.0
            if amount_paid < deposit:
                flash(f"Expensive test selected: a deposit of at least {money(deposit)} is required.", "danger")
                return redirect(url_for("order_new", patient_id=patient.id))

        if payment_mode == "pay_before" and amount_paid > total:
            flash("Amount paid cannot exceed the bill total.", "danger")
            return redirect(url_for("order_new", patient_id=patient.id))

        order = Order(
            order_no=next_code("ORD", Order, Order.order_no),
            patient_id=patient.id, created_by=current_user.id,
            requested_by=request.form.get("requested_by", "").strip(),
            consent=True, consent_type=consent_type, payment_mode=payment_mode,
            notes=request.form.get("notes", "").strip(),
        )
        db.session.add(order)
        db.session.flush()

        for t in chosen:
            item = OrderItem(order_id=order.id, test_id=t.id, price_at_order=t.price)
            db.session.add(item)
            db.session.flush()
            db.session.add(Sample(sample_no=f"S-{t.code}-{order.order_no[-4:]}",
                                  item=item, sample_type=t.sample_type, status="ordered"))

        bill = Bill(order_id=order.id, total=total, balance=total,
                    deposit_required=deposit, status="unpaid")
        db.session.add(bill)
        db.session.flush()

        if amount_paid > 0:
            db.session.add(Payment(bill_id=bill.id, amount=amount_paid,
                                   method=request.form.get("method", "Cash"),
                                   receipt_no=next_code("RCP", Payment, Payment.receipt_no),
                                   received_by=current_user.id))
            db.session.flush()
            bill.recalculate()

        db.session.commit()
        flash(f"Order {order.order_no} created for {patient.full_name}.", "success")
        return redirect(url_for("order_detail", order_id=order.id))

    patient_id = request.args.get("patient_id", type=int)
    patient = db.session.get(Patient, patient_id) if patient_id else None
    return render_template("order_new.html", patient=patient,
                           tests=db.session.scalars(db.select(Test).where(Test.active.is_(True)).order_by(Test.name)).all(),
                           all_patients=db.session.scalars(db.select(Patient).order_by(Patient.patient_no)).all(),
                           debts=debt_alerts(patient.id) if patient else [])


@app.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "danger")
        return redirect(url_for("orders"))
    return render_template("order_detail.html", order=order)


@app.route("/bills/<int:bill_id>/pay", methods=["POST"])
@role_required("receptionist", "admin")
def record_payment(bill_id):
    bill = db.session.get(Bill, bill_id)
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("billing"))
    amount = float(request.form.get("amount") or 0)
    if amount <= 0 or amount > bill.balance:
        flash("Enter an amount between 1 and the outstanding balance.", "danger")
        return redirect(url_for("order_detail", order_id=bill.order_id))
    payment = Payment(bill_id=bill.id, amount=amount,
                      method=request.form.get("method", "Cash"),
                      receipt_no=next_code("RCP", Payment, Payment.receipt_no),
                      received_by=current_user.id)
    db.session.add(payment)
    db.session.flush()
    bill.recalculate()
    db.session.commit()
    flash(f"Payment recorded. Receipt {payment.receipt_no}", "success")
    return redirect(url_for("receipt_print", payment_id=payment.id))


@app.route("/billing")
@login_required
def billing():
    status_filter = request.args.get("status", "")
    query = db.select(Bill).order_by(Bill.status, Bill.id.desc())
    if status_filter in ("unpaid", "partly_paid", "paid"):
        query = query.where(Bill.status == status_filter)
    bills = db.session.scalars(query.limit(200)).all()
    return render_template("billing.html", bills=bills, status_filter=status_filter)


@app.route("/print/receipt/<int:payment_id>")
@login_required
def receipt_print(payment_id):
    payment = db.session.get(Payment, payment_id)
    if not payment:
        flash("Receipt not found.", "danger")
        return redirect(url_for("billing"))
    return render_template("receipt.html", payment=payment)


# ------------------------------ Samples -------------------------------------
@app.route("/samples", methods=["GET", "POST"])
@role_required("technician", "senior", "admin")
def samples():
    if request.method == "POST":
        sample = db.session.get(Sample, int(request.form.get("sample_id")))
        if not sample:
            flash("Sample not found.", "danger")
            return redirect(url_for("samples"))
        action = request.form.get("action")
        if action == "collect":
            # Two-identifier check before labelling
            patient = sample.item.order.patient
            check = request.form.get("id_check", "").strip().lower()
            if check != f"{patient.patient_no} {patient.first_name}".lower():
                flash("Patient identity check failed. Enter patient number and first name exactly.", "danger")
                return redirect(url_for("samples"))
            sample.collected_at = datetime.now()
            sample.collected_by = current_user.id
            sample.status = "collected"
            sample.rejection_reason = ""
            flash(f"Sample {sample.sample_no} collected and labelled.", "success")
        elif action == "reject":
            reason = request.form.get("rejection_reason", "").strip()
            if not reason:
                flash("Give a reason for rejecting the sample.", "danger")
                return redirect(url_for("samples"))
            sample.status = "rejected"
            sample.rejection_reason = reason
            flash(f"Sample {sample.sample_no} rejected.", "warning")
        db.session.commit()
        return redirect(url_for("samples"))

    status = request.args.get("status", "")
    query = db.select(Sample).order_by(Sample.id.desc())
    if status:
        query = query.where(Sample.status == status)
    return render_template("samples.html", samples=db.session.scalars(query.limit(150)).all(), status=status)


# ------------------------------ Results -------------------------------------
@app.route("/results/entry", methods=["GET", "POST"])
@role_required("technician", "senior")
def result_entry():
    if request.method == "POST":
        sample = db.session.get(Sample, int(request.form.get("sample_id")))
        if not sample or sample.status == "rejected":
            flash("Sample cannot be tested.", "danger")
            return redirect(url_for("result_entry"))
        value = request.form.get("value", "").strip()
        if not value:
            flash("Result value is required.", "danger")
            return redirect(url_for("result_entry"))
        flag = evaluate_flag(sample.item.test, value, request.form.get("flag") or None)
        result = sample.result
        if result and not result.locked:
            result.value = value
            result.flag = flag
            result.comment = request.form.get("comment", "").strip()
            result.entered_by = current_user.id
            result.entered_at = datetime.now()
        else:
            sample.result = Result(
                value=value, flag=flag, comment=request.form.get("comment", "").strip(),
                entered_by=current_user.id,
            )
        sample.status = "testing"
        db.session.commit()
        flash(f"Result saved for {sample.sample_no} [{flag.upper()}]. Awaiting senior approval.", "success")
        return redirect(url_for("result_entry"))

    ready = db.session.scalars(
        db.select(Sample).where(Sample.status.in_(["collected", "testing"])).order_by(Sample.id)
    ).all()
    return render_template("results_entry.html", samples=ready)


@app.route("/approvals", methods=["GET", "POST"])
@role_required("senior")
def approvals():
    if request.method == "POST":
        result = db.session.get(Result, int(request.form.get("result_id")))
        if not result:
            flash("Result not found.", "danger")
            return redirect(url_for("approvals"))
        if request.form.get("action") == "approve":
            result.approved_by = current_user.id
            result.approved_at = datetime.now()
            result.locked = True
            result.sample.status = "approved"
            db.session.commit()
            flash(f"Result {result.sample.sample_no} approved and locked.", "success")
        elif request.form.get("action") == "correct":
            reason = request.form.get("reason", "").strip()
            if not reason:
                flash("A reason is required to correct an approved result.", "danger")
                return redirect(url_for("approvals"))
            new_value = request.form.get("new_value", "").strip()
            if not new_value:
                flash("New value is required.", "danger")
                return redirect(url_for("approvals"))
            old = result.value
            result.value = new_value
            result.flag = evaluate_flag(result.sample.item.test, new_value, request.form.get("flag") or None)
            result.version += 1
            db.session.add(ResultAudit(result_id=result.id, old_value=old, new_value=new_value,
                                       reason=reason, changed_by=current_user.id))
            db.session.commit()
            flash(f"Correction saved (version {result.version}) and audited.", "success")
        return redirect(url_for("approvals"))

    pending = db.session.scalars(db.select(Result).where(Result.approved_by.is_(None)).order_by(Result.entered_at)).all()
    approved = db.session.scalars(db.select(Result).where(Result.approved_by.is_not(None)).order_by(Result.approved_at.desc()).limit(25)).all()
    return render_template("approvals.html", pending=pending, approved=approved)


@app.route("/results/view")
@role_required("senior", "doctor", "admin")
def results_view():
    orders = db.session.scalars(db.select(Order).order_by(Order.order_date.desc()).limit(100)).all()
    return render_template("results_view.html", orders=orders)


@app.route("/orders/<int:order_id>/consultation", methods=["POST"])
@role_required("doctor")
def save_consultation(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "danger")
        return redirect(url_for("results_view"))
    note = order.consultation or Consultation(order_id=order.id, doctor_id=current_user.id)
    note.doctor_id = current_user.id
    note.interpretation = request.form.get("interpretation", "").strip()
    note.advice = request.form.get("advice", "").strip()
    note.referral = request.form.get("referral", "").strip()
    db.session.add(note)
    db.session.commit()
    flash("Interpretation and advice saved.", "success")
    return redirect(url_for("results_view"))


@app.route("/print/results/<int:order_id>")
@login_required
def results_print(order_id):
    """Result slip: never blocked by an unpaid bill (critical results policy)."""
    if current_user.role not in ("senior", "doctor", "admin"):
        flash("Only clinical/lab staff may print result slips.", "danger")
        return redirect(url_for("dashboard"))
    order = db.session.get(Order, order_id)
    if not order:
        flash("Order not found.", "danger")
        return redirect(url_for("results_view"))
    if any(item.sample and item.sample.status != "approved" for item in order.items):
        flash("Not all results have been approved yet.", "warning")
        return redirect(url_for("results_view"))
    return render_template("result_slip.html", order=order)


# ------------------------------ Administration -----------------------------
@app.route("/tests", methods=["GET", "POST"])
@role_required("admin")
def manage_tests():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        try:
            price = float(request.form.get("price") or 0)
        except ValueError:
            price = 0
        if not code or not name:
            flash("Test code and name are required.", "danger")
            return redirect(url_for("manage_tests"))
        existing = db.session.scalar(db.select(Test).where(Test.code == code))
        if not existing:
            db.session.add(Test(
                code=code, name=name, sample_type=request.form.get("sample_type", "Blood (EDTA)"),
                price=price, unit=request.form.get("unit", ""),
                normal_range=request.form.get("normal_range", ""),
                critical_low=float(request.form["critical_low"]) if request.form.get("critical_low") else None,
                critical_high=float(request.form["critical_high"]) if request.form.get("critical_high") else None,
                turnaround_hours=int(request.form.get("turnaround_hours") or 24),
            ))
        else:
            existing.name = name
            existing.price = price
            existing.normal_range = request.form.get("normal_range", "")
            existing.active = request.form.get("active") == "yes"
        db.session.commit()
        flash("Test catalogue updated.", "success")
        return redirect(url_for("manage_tests"))
    return render_template("tests.html", tests=db.session.scalars(db.select(Test).order_by(Test.name)).all())


@app.route("/stock", methods=["GET", "POST"])
@role_required("admin")
def stock():
    if request.method == "POST":
        item = db.session.get(StockItem, int(request.form.get("item_id") or 0))
        if request.form.get("action") == "add" and not item:
            name = request.form.get("name", "").strip()
            if name:
                db.session.add(StockItem(
                    name=name,
                    quantity=int(request.form.get("quantity") or 0),
                    reorder_level=int(request.form.get("reorder_level") or 10),
                    unit=request.form.get("unit", "pcs"),
                    expiry_date=date.fromisoformat(request.form["expiry_date"]) if request.form.get("expiry_date") else None,
                ))
        elif item and request.form.get("action") == "update":
            item.quantity = int(request.form.get("quantity") or 0)
            item.expiry_date = date.fromisoformat(request.form["expiry_date"]) if request.form.get("expiry_date") else None
        db.session.commit()
        flash("Stock updated.", "success")
        return redirect(url_for("stock"))
    return render_template("stock.html", items=db.session.scalars(db.select(StockItem).order_by(StockItem.name)).all())


@app.route("/users", methods=["GET", "POST"])
@role_required("admin")
def users():
    if request.method == "POST":
        if request.form.get("action") == "add":
            username = request.form.get("username", "").strip()
            if db.session.scalar(db.select(User).where(User.username == username)):
                flash("Username already exists.", "danger")
            elif username and request.form.get("password"):
                u = User(username=username, full_name=request.form.get("full_name", "").strip(),
                         role=request.form.get("role", "receptionist"))
                u.set_password(request.form["password"])
                db.session.add(u)
                db.session.commit()
                flash("User created.", "success")
        elif request.form.get("action") == "toggle":
            u = db.session.get(User, int(request.form.get("user_id")))
            if u and u.id != current_user.id:
                u.active = not u.active
                db.session.commit()
                flash("User access updated.", "success")
        return redirect(url_for("users"))
    return render_template("users.html", users=db.session.scalars(db.select(User).order_by(User.role, User.full_name)).all())


@app.route("/reports")
@role_required("admin", "senior", "doctor")
def reports():
    period = request.args.get("period", "month")  # day / month / all
    start = date.today() if period == "day" else (date.today().replace(day=1) if period == "month" else date(2000, 1, 1))
    payments = db.session.scalars(db.select(Payment).where(db.func.date(Payment.paid_at) >= start)).all()
    orders = db.session.scalars(db.select(Order).where(db.func.date(Order.order_date) >= start)).all()
    income = sum(p.amount for p in payments)
    by_method = {}
    for p in payments:
        by_method[p.method] = by_method.get(p.method, 0) + p.amount
    test_counts = {}
    for o in orders:
        for item in o.items:
            test_counts[item.test.name] = test_counts.get(item.test.name, 0) + 1
    critical = db.session.scalars(db.select(Result).where(Result.flag == "critical").order_by(Result.entered_at.desc()).limit(40)).all()
    debts = db.session.scalars(db.select(Bill).where(Bill.balance > 0).order_by(Bill.balance.desc())).all()
    return render_template("reports.html", period=period, income=income, payments_count=len(payments),
                           orders_count=len(orders), by_method=by_method, test_counts=test_counts,
                           critical=critical, debts=debts)


if __name__ == "__main__":
    with app.app_context():
        db.create_all()

    # Open the browser only after the server is ready to answer requests.
    import threading
    import time
    import webbrowser

    def open_browser_when_ready():
        time.sleep(1.2)
        webbrowser.open("http://127.0.0.1:5000")

    threading.Thread(target=open_browser_when_ready, daemon=True).start()
    print("\nKEEP THIS WINDOW OPEN while using LabCare. Close it to stop the server.")
    print("Browser: http://127.0.0.1:5000  |  Network: http://<this-PC-IP>:5000\n")
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)
