from datetime import datetime, date
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(60), nullable=False, default="PROJECT_MANAGER")
    branch_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("branch.branch_id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LoginAttempt(Base):
    __tablename__ = "login_attempt"

    attempt_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rate_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Company(Base):
    __tablename__ = "company"

    company_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    company_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False, default="AED")
    trn: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class Branch(Base):
    __tablename__ = "branch"

    branch_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("company.company_id"), nullable=False)
    branch_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class Customer(Base):
    __tablename__ = "customer"

    customer_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trn: Mapped[str | None] = mapped_column(String(60), nullable=True)
    billing_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class Project(Base):
    __tablename__ = "project"

    project_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("customer.customer_id"), nullable=False)
    branch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("branch.branch_id"), nullable=False)
    project_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    project_name: Mapped[str] = mapped_column(String(200), nullable=False)
    project_manager_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_value: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    retention_pct: Mapped[float] = mapped_column(Numeric(6, 2), default=10.0, nullable=False)
    advance_pct: Mapped[float] = mapped_column(Numeric(6, 2), default=10.0, nullable=False)
    baseline_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="SETUP")
    # SETUP -> ACTIVE -> CLOSURE_REVIEW -> CLOSED_READ_ONLY -> REOPENED_CONTROLLED

    sites: Mapped[list["Site"]] = relationship(back_populates="project")


class Site(Base):
    __tablename__ = "site"

    site_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    site_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")

    project: Mapped["Project"] = relationship(back_populates="sites")


class Warehouse(Base):
    __tablename__ = "warehouse"

    warehouse_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("branch.branch_id"), nullable=False)
    project_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=True)
    warehouse_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    warehouse_type: Mapped[str] = mapped_column(String(40), nullable=False, default="MAIN_YARD")
    # MAIN_YARD, SITE_STORE, QUARANTINE, IN_TRANSIT
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class ProjectMember(Base):
    __tablename__ = "project_member"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member_proj_user"),)

    member_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    project_role: Mapped[str] = mapped_column(String(60), nullable=False, default="SITE_ENGINEER")
    added_at_utc: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class StorageLocation(Base):
    __tablename__ = "storage_location"

    location_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    warehouse_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("warehouse.warehouse_id"), nullable=False)
    location_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    location_type: Mapped[str] = mapped_column(String(40), nullable=False, default="USABLE")
    # USABLE, PROJECT_ALLOCATED, QUARANTINE, BULK_YARD, RECEIVING
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class ApiRateLimit(Base):
    __tablename__ = "api_rate_limit"

    bucket_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    request_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class HttpMetricCounter(Base):
    __tablename__ = "http_metric_counter"

    metric_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    metric_type: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    path: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    label: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    int_value: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    float_value: Mapped[float] = mapped_column(default=0.0, nullable=False)
