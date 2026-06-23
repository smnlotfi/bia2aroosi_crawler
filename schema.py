from datetime import datetime
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, Text,
    DateTime, Date, Enum, ForeignKey, UniqueConstraint, Index
)
from sqlalchemy.orm import declarative_base, relationship
import enum

Base = declarative_base()


# ─── Enums ────────────────────────────────────────────────────────────────────

class PhoneType(enum.Enum):
    mobile = "mobile"
    landline = "landline"


class Platform(enum.Enum):
    instagram = "instagram"
    telegram = "telegram"
    website = "website"
    whatsapp = "whatsapp"


# ─── Categories ───────────────────────────────────────────────────────────────

class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    slug = Column(String(120), nullable=False, unique=True)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    source_url = Column(String(500), nullable=True)  # لینک صفحه لیست در بیاتوعروسی

    # self-referential
    parent = relationship("Category", back_populates="children", remote_side=[id])
    children = relationship("Category", back_populates="parent")
    salons = relationship("Salon", back_populates="category")

    __table_args__ = (
        Index("ix_categories_parent_id", "parent_id"),
    )

    def __repr__(self):
        return f"<Category id={self.id} slug={self.slug!r}>"


# ─── Salons ───────────────────────────────────────────────────────────────────

class Salon(Base):
    __tablename__ = "salons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(String(20), nullable=False, unique=True)   # شناسه داخلی بیاتوعروسی
    slug = Column(String(200), nullable=False, unique=True)        # bahare_kalhor_beauty
    name = Column(String(200), nullable=False)
    city = Column(String(100), nullable=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    manager_name = Column(String(100), nullable=True)

    # آدرس و موقعیت
    address = Column(Text, nullable=True)
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)

    # آمار
    rating_value = Column(Float, nullable=True)
    rating_count = Column(Integer, default=0)
    view_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    discount_percent = Column(Integer, nullable=True)

    # محتوا
    description = Column(Text, nullable=True)
    booking_url = Column(String(500), nullable=True)    # لینک رزرو آنلاین

    # زمان‌بندی کرال
    crawled_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # روابط
    category = relationship("Category", back_populates="salons")
    phones = relationship("SalonPhone", back_populates="salon", cascade="all, delete-orphan")
    services = relationship("SalonService", back_populates="salon", cascade="all, delete-orphan")
    images = relationship("SalonImage", back_populates="salon", cascade="all, delete-orphan", order_by="SalonImage.sort_order")
    social_links = relationship("SalonSocialLink", back_populates="salon", cascade="all, delete-orphan")
    comments = relationship("Comment", back_populates="salon", cascade="all, delete-orphan")
    awards = relationship("SalonAward", back_populates="salon", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_salons_city", "city"),
        Index("ix_salons_category_id", "category_id"),
        Index("ix_salons_rating_value", "rating_value"),
    )

    def __repr__(self):
        return f"<Salon id={self.id} slug={self.slug!r}>"


# ─── Phones ───────────────────────────────────────────────────────────────────

class SalonPhone(Base):
    __tablename__ = "salon_phones"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    phone_number = Column(String(20), nullable=False)
    phone_type = Column(Enum(PhoneType), nullable=False)

    salon = relationship("Salon", back_populates="phones")

    __table_args__ = (
        UniqueConstraint("salon_id", "phone_number", name="uq_salon_phone"),
        Index("ix_salon_phones_salon_id", "salon_id"),
    )


# ─── Services ─────────────────────────────────────────────────────────────────

class SalonService(Base):
    __tablename__ = "salon_services"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    service_name = Column(String(100), nullable=False)
    service_slug = Column(String(120), nullable=True)   # hair / nail / makeup / ...

    salon = relationship("Salon", back_populates="services")

    __table_args__ = (
        UniqueConstraint("salon_id", "service_slug", name="uq_salon_service"),
        Index("ix_salon_services_salon_id", "salon_id"),
    )


# ─── Images ───────────────────────────────────────────────────────────────────

class SalonImage(Base):
    __tablename__ = "salon_images"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    image_id = Column(String(50), nullable=True)    # 48505-135798
    caption = Column(String(300), nullable=True)
    url_original = Column(String(500), nullable=False)
    url_gallery = Column(String(500), nullable=True)
    url_vip = Column(String(500), nullable=True)
    sort_order = Column(Integer, default=0)

    salon = relationship("Salon", back_populates="images")

    __table_args__ = (
        UniqueConstraint("salon_id", "image_id", name="uq_salon_image"),
        Index("ix_salon_images_salon_id", "salon_id"),
    )


# ─── Social Links ─────────────────────────────────────────────────────────────

class SalonSocialLink(Base):
    __tablename__ = "salon_social_links"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    platform = Column(Enum(Platform), nullable=False)
    url = Column(String(500), nullable=False)

    salon = relationship("Salon", back_populates="social_links")

    __table_args__ = (
        UniqueConstraint("salon_id", "platform", name="uq_salon_platform"),
        Index("ix_salon_social_links_salon_id", "salon_id"),
    )


# ─── Comments ─────────────────────────────────────────────────────────────────

class Comment(Base):
    __tablename__ = "comments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    source_comment_id = Column(String(30), nullable=False)   # data-cid از HTML
    author_name = Column(String(100), nullable=True)
    body = Column(Text, nullable=False)
    comment_date = Column(Date, nullable=True)
    crawled_at = Column(DateTime, default=datetime.utcnow)

    salon = relationship("Salon", back_populates="comments")
    replies = relationship("CommentReply", back_populates="comment", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("salon_id", "source_comment_id", name="uq_salon_comment"),
        Index("ix_comments_salon_id", "salon_id"),
    )

    def __repr__(self):
        return f"<Comment id={self.id} source_id={self.source_comment_id!r}>"


class CommentReply(Base):
    __tablename__ = "comment_replies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    comment_id = Column(Integer, ForeignKey("comments.id"), nullable=False)
    author_name = Column(String(100), nullable=True)
    body = Column(Text, nullable=False)
    reply_date = Column(Date, nullable=True)

    comment = relationship("Comment", back_populates="replies")

    __table_args__ = (
        Index("ix_comment_replies_comment_id", "comment_id"),
    )


# ─── Awards ───────────────────────────────────────────────────────────────────

class SalonAward(Base):
    __tablename__ = "salon_awards"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    award_year = Column(String(10), nullable=True)    # 1397 / 1398 / ...
    award_label = Column(String(200), nullable=True)

    salon = relationship("Salon", back_populates="awards")

    __table_args__ = (
        UniqueConstraint("salon_id", "award_year", name="uq_salon_award_year"),
        Index("ix_salon_awards_salon_id", "salon_id"),
    )


# ─── Create all tables ────────────────────────────────────────────────────────

def create_tables(db_url: str):
    engine = create_engine(db_url, echo=True)
    Base.metadata.create_all(engine)
    return engine


if __name__ == "__main__":
    # برای تست با SQLite
    engine = create_tables("sqlite:///salon_crawler.db")
    print("✅ All tables created successfully.")