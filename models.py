"""Database models for the Independent Laboratory Management System (sample)."""
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(30), nullable=False)  # receptionist, technician, senior, doctor, admin
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return self.active

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    def can(self, *roles):
        return self.role in roles


class Patient(db.Model):
    __tablename__ = "patients"
    id = db.Column(db.Integer, primary_key=True)
    patient_no = db.Column(db.String(20), unique=True, nullable=False, index=True)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    sex = db.Column(db.String(10), nullable=False)
    dob = db.Column(db.Date, nullable=True)
    phone = db.Column(db.String(30), nullable=False, index=True)
    address = db.Column(db.String(200))
    next_of_kin = db.Column(db.String(120))
    next_of_kin_phone = db.Column(db.String(30))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Test(db.Model):
    __tablename__ = "tests"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    sample_type = db.Column(db.String(60), nullable=False, default="Blood")
    price = db.Column(db.Float, nullable=False, default=0)
    unit = db.Column(db.String(30), default="")
    normal_range = db.Column(db.String(60), default="")   # e.g. "12.0-16.0" or "Negative"
    critical_low = db.Column(db.Float, nullable=True)
    critical_high = db.Column(db.Float, nullable=True)
    turnaround_hours = db.Column(db.Integer, default=24)
    active = db.Column(db.Boolean, default=True, nullable=False)


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(20), unique=True, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    requested_by = db.Column(db.String(120), default="")
    consent = db.Column(db.Boolean, default=False, nullable=False)
    consent_type = db.Column(db.String(40), default="General")  # General / HIV Counselling
    payment_mode = db.Column(db.String(15), nullable=False, default="pay_before")  # pay_before / pay_after
    order_date = db.Column(db.DateTime, default=datetime.now, nullable=False)
    notes = db.Column(db.String(300), default="")

    patient = db.relationship("Patient")
    creator = db.relationship("User", foreign_keys=[created_by])
    items = db.relationship("OrderItem", backref="order", cascade="all, delete-orphan")
    bill = db.relationship("Bill", backref="order", uselist=False, cascade="all, delete-orphan")
    consultation = db.relationship("Consultation", backref="order", uselist=False, cascade="all, delete-orphan")


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    test_id = db.Column(db.Integer, db.ForeignKey("tests.id"), nullable=False)
    price_at_order = db.Column(db.Float, nullable=False)

    test = db.relationship("Test")
    sample = db.relationship("Sample", backref="item", uselist=False, cascade="all, delete-orphan")


class Sample(db.Model):
    __tablename__ = "samples"
    id = db.Column(db.Integer, primary_key=True)
    sample_no = db.Column(db.String(24), unique=True, nullable=False, index=True)
    order_item_id = db.Column(db.Integer, db.ForeignKey("order_items.id"), nullable=False, index=True)
    sample_type = db.Column(db.String(60), nullable=False)
    collected_at = db.Column(db.DateTime, nullable=True)
    collected_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    status = db.Column(db.String(20), default="ordered", nullable=False)  # ordered, collected, rejected, testing, approved
    rejection_reason = db.Column(db.String(200), default="")

    collector = db.relationship("User", foreign_keys=[collected_by])
    result = db.relationship("Result", backref="sample", uselist=False, cascade="all, delete-orphan")


class Result(db.Model):
    __tablename__ = "results"
    id = db.Column(db.Integer, primary_key=True)
    sample_id = db.Column(db.Integer, db.ForeignKey("samples.id"), nullable=False, unique=True, index=True)
    value = db.Column(db.String(80), nullable=False)
    flag = db.Column(db.String(15), default="normal", nullable=False)  # normal, abnormal, critical
    comment = db.Column(db.String(300), default="")
    entered_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    entered_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    locked = db.Column(db.Boolean, default=False, nullable=False)
    version = db.Column(db.Integer, default=1, nullable=False)

    entry_user = db.relationship("User", foreign_keys=[entered_by])
    approval_user = db.relationship("User", foreign_keys=[approved_by])
    audits = db.relationship("ResultAudit", backref="result", cascade="all, delete-orphan", order_by="ResultAudit.changed_at")


class ResultAudit(db.Model):
    """Every change to a result records who, when, old/new value and reason."""
    __tablename__ = "result_audits"
    id = db.Column(db.Integer, primary_key=True)
    result_id = db.Column(db.Integer, db.ForeignKey("results.id"), nullable=False)
    old_value = db.Column(db.String(80))
    new_value = db.Column(db.String(80))
    reason = db.Column(db.String(300), nullable=False)
    changed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    changed_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    user = db.relationship("User")


class Bill(db.Model):
    __tablename__ = "bills"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), unique=True, nullable=False, index=True)
    total = db.Column(db.Float, nullable=False)
    amount_paid = db.Column(db.Float, default=0, nullable=False)
    balance = db.Column(db.Float, nullable=False)
    deposit_required = db.Column(db.Float, default=0, nullable=False)
    status = db.Column(db.String(15), default="unpaid", nullable=False)  # unpaid, partly_paid, paid

    payments = db.relationship("Payment", backref="bill", cascade="all, delete-orphan", order_by="Payment.paid_at")

    def recalculate(self):
        self.amount_paid = sum(p.amount for p in self.payments)
        self.balance = round(max(0.0, self.total - self.amount_paid), 2)
        if self.balance <= 0:
            self.status = "paid"
        elif self.amount_paid > 0:
            self.status = "partly_paid"
        else:
            self.status = "unpaid"


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    bill_id = db.Column(db.Integer, db.ForeignKey("bills.id"), nullable=False, index=True)
    amount = db.Column(db.Float, nullable=False)
    method = db.Column(db.String(30), default="Cash", nullable=False)  # Cash, Mobile Money, Card, Bank
    receipt_no = db.Column(db.String(25), unique=True, nullable=False)
    paid_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    received_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    user = db.relationship("User")


class StockItem(db.Model):
    __tablename__ = "stock_items"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, default=0, nullable=False)
    reorder_level = db.Column(db.Integer, default=10, nullable=False)
    unit = db.Column(db.String(30), default="pcs")
    expiry_date = db.Column(db.Date, nullable=True)

    @property
    def low(self):
        return self.quantity <= self.reorder_level


class Consultation(db.Model):
    """Doctor / clinical officer interpretation, advice and referral."""
    __tablename__ = "consultations"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), unique=True, nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    interpretation = db.Column(db.Text, default="")
    advice = db.Column(db.Text, default="")
    referral = db.Column(db.String(200), default="")
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    doctor = db.relationship("User")
