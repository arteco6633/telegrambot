"""Админ: загрузка материалов через бота (отправка файла → сохранение file_id)."""
from aiogram import Router, F
from aiogram.types import Message
from sqlalchemy import select

from config import ADMIN_IDS
from database import get_session_maker, Material, BotText

router = Router()


@router.message(F.from_user.id.in_(ADMIN_IDS), F.photo, F.caption)
async def admin_set_welcome_photo(message: Message):
    """Фото с подписью «привет» или «приветствие» — установить как фото к приветствию."""
    cap = (message.caption or "").strip().lower()
    if cap not in ("привет", "приветствие", "welcome"):
        await message.answer("Отправь фото с подписью «привет» — для фото приветствия, или без подписи — чтобы добавить как материал.")
        return
    photo = message.photo[-1]
    sm = get_session_maker()
    async with sm() as session:
        for key, value in [("welcome_photo_file_id", photo.file_id), ("welcome_photo_path", "")]:
            r = await session.execute(select(BotText).where(BotText.key == key))
            t = r.scalar_one_or_none()
            if t:
                t.value = value
            else:
                session.add(BotText(key=key, value=value))
        await session.commit()
    await message.answer("Фото приветствия обновлено. Теперь при /start будет отправляться это изображение с текстом приветствия.")


@router.message(F.from_user.id.in_(ADMIN_IDS), F.document)
async def admin_upload_document(message: Message):
    doc = message.document
    sm = get_session_maker()
    async with sm() as session:
        name = doc.file_name or "Документ"
        mat = Material(name=name, file_id=doc.file_id, file_type="document")
        session.add(mat)
        await session.commit()
    await message.answer(f"Материал «{name}» добавлен (документ).")


@router.message(F.from_user.id.in_(ADMIN_IDS), F.video)
async def admin_upload_video(message: Message):
    video = message.video
    sm = get_session_maker()
    async with sm() as session:
        name = video.file_name or "Видео"
        mat = Material(name=name, file_id=video.file_id, file_type="video")
        session.add(mat)
        await session.commit()
    await message.answer(f"Материал «{name}» добавлен (видео).")


@router.message(F.from_user.id.in_(ADMIN_IDS), F.photo)
async def admin_upload_photo(message: Message):
    """Фото без подписи «привет» — добавить как материал. С подписью «привет» — фото приветствия (обрабатывается выше)."""
    photo = message.photo[-1]
    sm = get_session_maker()
    async with sm() as session:
        mat = Material(name="Фото", file_id=photo.file_id, file_type="photo")
        session.add(mat)
        await session.commit()
    await message.answer("Материал «Фото» добавлен. Чтобы сделать фото приветствием — отправь фото с подписью «привет».")
