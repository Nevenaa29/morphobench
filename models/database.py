# Ovaj fajl pravi vezu sa SQLite bazom.
# Ovde su i tabele (eksperimenti, rezultati, metrike, greške).

import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

from config import settings


# vraća trenutno vreme (UTC)
def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
)

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Experiment(Base):
    __tablename__ = "experiments"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    model_name = Column(String, nullable=False)
    model_version = Column(String)
    dataset_name = Column(String, nullable=False)
    dataset_size = Column(Integer)
    parameters = Column(Text)
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime, default=utcnow)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    duration_seconds = Column(Float)
    notes = Column(Text)
    progress = Column(Float, default=0.0)
    tokens_processed = Column(Integer, default=0)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="ck_experiments_status",
        ),
    )

    results = relationship("Result", back_populates="experiment", cascade="all, delete-orphan")
    metrics = relationship("Metric", back_populates="experiment", cascade="all, delete-orphan")
    errors = relationship("ErrorLog", back_populates="experiment", cascade="all, delete-orphan")
    system_metrics = relationship("SystemMetric", back_populates="experiment", cascade="all, delete-orphan")


class Result(Base):
    __tablename__ = "results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    experiment_id = Column(String, ForeignKey("experiments.id"), index=True)
    word = Column(String, nullable=False)
    pos = Column(String)
    msd = Column(String)
    predicted_stem = Column(String)
    predicted_lemma = Column(String)
    gold_stem = Column(String)
    gold_lemma = Column(String)
    is_correct_stem = Column(Integer)
    is_correct_lemma = Column(Integer)
    processing_time_ms = Column(Float)
    sentence_id = Column(Integer)

    experiment = relationship("Experiment", back_populates="results")


class Metric(Base):
    __tablename__ = "metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    experiment_id = Column(String, ForeignKey("experiments.id"), index=True)
    metric_name = Column(String, nullable=False)
    metric_value = Column(Float, nullable=False)
    category = Column(String)
    measured_at = Column(DateTime, default=utcnow)

    experiment = relationship("Experiment", back_populates="metrics")


class ErrorLog(Base):
    __tablename__ = "error_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    experiment_id = Column(String, ForeignKey("experiments.id"), index=True)
    word = Column(String)
    pos = Column(String)
    msd = Column(String)
    predicted = Column(String)
    expected = Column(String)
    error_type = Column(String)
    sentence_text = Column(Text)

    experiment = relationship("Experiment", back_populates="errors")


class SystemMetric(Base):
    __tablename__ = "system_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    experiment_id = Column(String, ForeignKey("experiments.id"), index=True)
    timestamp = Column(DateTime, default=utcnow)
    cpu_percent = Column(Float)
    memory_mb = Column(Float)
    gpu_percent = Column(Float)
    gpu_memory_mb = Column(Float)

    experiment = relationship("Experiment", back_populates="system_metrics")


class LoadTestRun(Base):
    __tablename__ = "load_test_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    model_name = Column(String, nullable=False)
    task = Column(String)
    users = Column(Integer, nullable=False)
    spawn_rate = Column(Float)
    duration_seconds = Column(Float)
    payload_tokens = Column(Integer)
    requests = Column(Integer)
    failures = Column(Integer)
    failure_rate = Column(Float)
    rps = Column(Float)
    avg_ms = Column(Float)
    median_ms = Column(Float)
    p95_ms = Column(Float)
    p99_ms = Column(Float)
    tokens_per_second = Column(Float)
    cpu_avg_percent = Column(Float)
    memory_avg_mb = Column(Float)
    created_at = Column(DateTime, default=utcnow)
    notes = Column(Text)


_ADDED_COLUMNS = {
    "experiments": {
        "progress": "FLOAT DEFAULT 0",
        "tokens_processed": "INTEGER DEFAULT 0",
    },
}


# pravi tabele i dodaje kolone koje fale
def init_db(bind=None) -> None:
    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name != "sqlite":
        return
    with bind.begin() as connection:
        for table, columns in _ADDED_COLUMNS.items():
            existing = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")}
            for name, ddl in columns.items():
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


# daje sesiju baze za jedan zahtev i zatvara je na kraju
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
