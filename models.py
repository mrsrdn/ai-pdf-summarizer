from datetime import datetime, timedelta
from sqlalchemy import create_engine, Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from werkzeug.security import generate_password_hash, check_password_hash
import os

# Ortam değişkeninden veritabanı URL'sini al
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///app.db")

# Veritabanı bağlantısı
engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine)

# SQLAlchemy Base
class Base(DeclarativeBase):
    pass

# Kullanıcı tablosu
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    credits: Mapped[int] = mapped_column(Integer, default=0)
    plan: Mapped[str] = mapped_column(String(50), default="free")
    renew_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.utcnow() + timedelta(days=30))

    # İlişki
    events: Mapped[list["Event"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    # Şifre işlemleri
    def set_password(self, pwd: str):
        self.password_hash = generate_password_hash(pwd)

    def check_password(self, pwd: str) -> bool:
        return check_password_hash(self.password_hash, pwd)

# Özetleme event tablosu
class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_cost: Mapped[int] = mapped_column(Integer, default=0)  # kredi
    meta: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="events")

# Veritabanı başlatma fonksiyonu
def init_db():
    Base.metadata.create_all(engine)
