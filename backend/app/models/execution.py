from datetime import datetime, date
from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Employee(Base):
    __tablename__ = "employee"

    employee_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    branch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("branch.branch_id"), nullable=False)
    employee_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    trade: Mapped[str] = mapped_column(String(80), nullable=False)
    employment_type: Mapped[str] = mapped_column(String(40), nullable=False, default="DIRECT_PERMANENT")
    hourly_cost_rate: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=25.0)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class WorkOrder(Base):
    __tablename__ = "work_order"

    work_order_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    site_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("site.site_id"), nullable=True)
    activity_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("activity.activity_id"), nullable=False)
    boq_item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("boq_item.boq_item_id"), nullable=True)
    work_order_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    planned_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    accepted_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    uom: Mapped[str] = mapped_column(String(30), nullable=False)
    measurement_mode: Mapped[str] = mapped_column(String(40), nullable=False, default="UNIT_RATE")
    # UNIT_RATE, LUMP_SUM, MILESTONE, TIME_AND_MATERIAL
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> APPROVED -> IN_PROGRESS -> STANDBY -> COMPLETED -> CLOSED


class EmployeeAssignment(Base):
    __tablename__ = "employee_assignment"

    assignment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("employee.employee_id"), nullable=False)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("work_order.work_order_id"), nullable=False)
    equipment_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    start_at_utc: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_at_utc: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    planned_hours: Mapped[float] = mapped_column(Numeric(8, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PLANNED")


class DailyProgress(Base):
    __tablename__ = "daily_progress"

    progress_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("work_order.work_order_id"), nullable=False)
    shift_id: Mapped[str] = mapped_column(String(30), nullable=False, default="DAY_SHIFT")
    submitted_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    output_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    labour_hours: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    labour_cost: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    equipment_hours: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    equipment_cost: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    evidence_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    delay_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="SUBMITTED")
    # SUBMITTED -> APPROVED -> NCR_REWORK -> RESUBMITTED


class Inspection(Base):
    __tablename__ = "inspection"

    inspection_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("work_order.work_order_id"), nullable=False)
    progress_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("daily_progress.progress_id"), nullable=False)
    inspection_type: Mapped[str] = mapped_column(String(60), nullable=False, default="SUPERVISOR_DAILY")
    result: Mapped[str] = mapped_column(String(40), nullable=False)
    # ACCEPTED, NCR_REWORK, STANDBY
    findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    inspector_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    inspected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
