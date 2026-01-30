"""Планировщик: ежедневная рассылка прогрева (день 1–14)."""
import asyncio
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from database import get_session_maker, User, DailyWarmup
from config import WARMUP_DAYS

logger = logging.getLogger(__name__)

# Бот инжектируется при старте
_bot = None


def set_bot(bot):
    global _bot
    _bot = bot


async def send_daily_warmup():
    """Раз в день проверяем пользователей и отправляем следующее сообщение прогрева."""
    if _bot is None:
        return
    sm = get_session_maker()
    async with sm() as session:
        # Пользователи в прогреве: подписаны, уже получили материал (current_warmup_day >= 0), не закончили 14 дней
        r = await session.execute(
            select(User).where(
                User.is_active == True,
                User.current_warmup_day < WARMUP_DAYS,
                User.subscribed_at.isnot(None),
            )
        )
        users = list(r.scalars().all())

        for user in users:
            next_day = user.current_warmup_day + 1
            if next_day > WARMUP_DAYS:
                continue
            # Проверяем: прошло ли достаточно времени с последней рассылки (примерно 24 часа)
            now = datetime.utcnow()
            last = user.last_warmup_sent_at or user.subscribed_at
            if last and (now - last).total_seconds() < 23 * 3600:  # минимум ~23 ч между сообщениями (раз в день)
                continue
            # Получаем контент для дня next_day
            rw = await session.execute(
                select(DailyWarmup).where(DailyWarmup.day == next_day, DailyWarmup.is_active == True)
            )
            warmup = rw.scalar_one_or_none()
            if not warmup:
                continue
            try:
                text = f"День {next_day}. {warmup.message_text}"
                if warmup.video_url:
                    text += f"\n\n🎬 Видео: {warmup.video_url}"
                await _bot.send_message(user.telegram_id, text)
                user.current_warmup_day = next_day
                user.last_warmup_sent_at = now
                await session.commit()
            except Exception as e:
                logger.exception("Ошибка отправки прогрева пользователю %s: %s", user.telegram_id, e)
                await session.rollback()


def start_scheduler():
    """Запуск проверки раз в час (в проде можно раз в день)."""
    scheduler = AsyncIOScheduler()
    scheduler.add_job(send_daily_warmup, IntervalTrigger(hours=1), id="daily_warmup")
    scheduler.start()
    logger.info("Scheduler started: daily warmup check every 1 hour")
    return scheduler
