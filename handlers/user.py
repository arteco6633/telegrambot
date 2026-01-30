"""Отписка и прочие действия пользователя."""
from datetime import datetime

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session_maker, User

router = Router()


@router.callback_query(F.data == "unsubscribe")
async def unsubscribe(callback: CallbackQuery):
    sm = get_session_maker()
    async with sm() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            user.is_active = False
            user.unsubscribed_at = datetime.utcnow()
            await session.commit()
    await callback.answer("Ты отписался от рассылки. Напиши /start, если захочешь снова получать материалы.")
    await callback.message.answer("Ты отписался от рассылки. Напиши /start, если захочешь снова получать материалы.")


@router.message(F.text.lower().in_({"отписаться", "отписка", "стоп"}))
async def unsubscribe_text(message: Message):
    sm = get_session_maker()
    async with sm() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            user.is_active = False
            user.unsubscribed_at = datetime.utcnow()
            await session.commit()
    await message.answer("Ты отписался от рассылки. Напиши /start, если захочешь снова получать материалы.")
