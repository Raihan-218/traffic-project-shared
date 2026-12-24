"""Database tables.

Module owner: Vaibhav Malav (Database Design)

Tables follow the datastore described in SRS section 4.1: junctions, approaches,
traffic counts, signal history, emergency events and users, plus an audit log.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, String,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10))
    __table_args__ = (CheckConstraint("role IN ('admin','operator','viewer')", name="valid_role"),)


class Junction(Base):
    __tablename__ = "junctions"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Approach(Base):
    __tablename__ = "approaches"
    junction_id: Mapped[str] = mapped_column(ForeignKey("junctions.id"), primary_key=True)
    name: Mapped[str] = mapped_column(String(50), primary_key=True)


def approach_key() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["junction_id", "approach"],
                                ["approaches.junction_id", "approaches.name"])


class TrafficCount(Base):
    __tablename__ = "traffic_counts"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    junction_id: Mapped[str] = mapped_column(String(20))
    approach: Mapped[str] = mapped_column(String(50))
    source: Mapped[str] = mapped_column(String(12))
    car: Mapped[int] = mapped_column(Integer, default=0)
    two_wheeler: Mapped[int] = mapped_column(Integer, default=0)
    auto: Mapped[int] = mapped_column(Integer, default=0)
    lcv: Mapped[int] = mapped_column(Integer, default=0)
    bus: Mapped[int] = mapped_column(Integer, default=0)
    truck: Mapped[int] = mapped_column(Integer, default=0)
    bicycle: Mapped[int] = mapped_column(Integer, default=0)
    density_pcu: Mapped[float] = mapped_column(Float)
    passed: Mapped[int] = mapped_column(Integer, default=0)  # since the previous row
    __table_args__ = (
        approach_key(),
        CheckConstraint("density_pcu >= 0 AND passed >= 0", name="counts_not_negative"),
        Index("ix_counts_junction_time", "junction_id", "at"),
    )


class SignalEvent(Base):
    """One row for every green phase that starts."""
    __tablename__ = "signal_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    junction_id: Mapped[str] = mapped_column(String(20))
    approach: Mapped[str] = mapped_column(String(50))
    planned_green_s: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(String(80))
    __table_args__ = (approach_key(), Index("ix_signals_junction_time", "junction_id", "at"))


class EmergencyEvent(Base):
    __tablename__ = "emergency_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    junction_id: Mapped[str] = mapped_column(String(20))
    approach: Mapped[str] = mapped_column(String(50))
    source: Mapped[str] = mapped_column(String(60))
    accepted: Mapped[bool]
    __table_args__ = (approach_key(),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    actor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(200))
