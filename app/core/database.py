from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings

engine = create_engine(settings.DATABASE_URL)
if engine.dialect.name == "postgresql":
    engine = engine.execution_options(schema_translate_map={None: "saas_sched"})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class WorkspaceRecord(Base):
    __abstract__ = True
    __table_args__ = {"schema": "workspace"}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
