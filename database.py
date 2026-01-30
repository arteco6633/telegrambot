"""База данных: модели и сессия."""
from datetime import datetime
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config import DATABASE_URL


class Base(DeclarativeBase):
    pass


class User(Base):
    """Пользователь бота."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subscribed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # не отписался
    current_warmup_day: Mapped[int] = mapped_column(Integer, default=0)  # 0 = только получил материал
    last_warmup_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Material(Base):
    """Бесплатный материал (файл/документ/видео)."""
    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[str | None] = mapped_column(String(512), nullable=True)  # telegram file_id
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)  # локальный путь
    file_type: Mapped[str] = mapped_column(String(50), default="document")  # document, video, photo
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DailyWarmup(Base):
    """Сообщение и ссылка на видео для дня прогрева (1–14)."""
    __tablename__ = "daily_warmup"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[int] = mapped_column(Integer, unique=True)  # 1..14
    message_text: Mapped[str] = mapped_column(Text)
    video_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BotText(Base):
    """Тексты бота (приветствие, сообщение перед материалом и т.д.)."""
    __tablename__ = "bot_texts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# Текстовые ключи по умолчанию
DEFAULT_TEXTS = {
    "welcome": "Привет! 👋 Рад, что ты здесь. Сейчас отправлю тебе бесплатный материал — пользуйся на здоровье. Дальше буду присылать полезные видео и советы каждый день.",
    "before_material": "Вот твой материал. Сохрани и используй. Буду писать тебе ещё 14 дней с видео и полезностями.",
    "after_material": "Материал отправлен. Жди завтра первое сообщение из серии — не пропусти.",
}


def get_engine():
    return create_async_engine(DATABASE_URL, echo=False)


def get_session_maker():
    return async_sessionmaker(get_engine(), class_=AsyncSession, expire_on_commit=False)


async def init_db():
    """Создание таблиц и дефолтных текстов."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = get_session_maker()
    async with sm() as session:
        for key, value in DEFAULT_TEXTS.items():
            from sqlalchemy import select
            from sqlalchemy.dialects.sqlite import insert
            stmt = insert(BotText).values(key=key, value=value).on_conflict_do_update(
                index_elements=["key"], set_={"value": value, "updated_at": datetime.utcnow()}
            )
            await session.execute(stmt)
        await session.commit()
    await engine.dispose()
