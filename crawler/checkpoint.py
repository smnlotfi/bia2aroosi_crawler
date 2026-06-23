"""SQLite checkpoint tables for resumable crawling."""

from datetime import datetime

from sqlalchemy import (
    Column, DateTime, Integer, String, Text, create_engine, Index,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from schema import Base as SalonBase

CheckpointBase = declarative_base()


class CrawlProvinceState(CheckpointBase):
    __tablename__ = "crawl_province_state"

    province_code = Column(String(4), primary_key=True)
    status = Column(String(20), nullable=False, default="pending")  # pending|discovered|done
    salon_count = Column(Integer, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CrawlQueue(CheckpointBase):
    __tablename__ = "crawl_queue"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(String(20), nullable=False, unique=True)
    slug = Column(String(200), nullable=False)
    profile_url = Column(String(500), nullable=False)
    province_code = Column(String(4), nullable=False)
    city_slug = Column(String(100), nullable=False)
    list_name = Column(String(300), nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending|scraped|failed|exported
    error = Column(Text, nullable=True)
    retries = Column(Integer, default=0)
    discovered_at = Column(DateTime, default=datetime.utcnow)
    scraped_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_crawl_queue_status", "status"),
        Index("ix_crawl_queue_province", "province_code"),
    )


class ImageDownload(CheckpointBase):
    __tablename__ = "image_downloads"

    url = Column(String(500), primary_key=True)
    local_path = Column(String(500), nullable=False)
    checksum = Column(String(128), nullable=True)
    status = Column(String(20), nullable=False, default="done")


def init_db(db_path: str = "salon_crawler.db"):
    engine = create_engine(f"sqlite:///{db_path}")
    SalonBase.metadata.create_all(engine)
    CheckpointBase.metadata.create_all(engine)
    return engine


def get_session(db_path: str = "salon_crawler.db") -> Session:
    engine = init_db(db_path)
    return sessionmaker(bind=engine)()
