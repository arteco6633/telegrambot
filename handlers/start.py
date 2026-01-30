"""Обработка /start и выдача материала."""
import logging
from datetime import datetime

from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.filters import CommandStart
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session_maker, User, Material, BotText
from config import UPLOADS_DIR, CHANNEL_USERNAME

router = Router()
logger = logging.getLogger(__name__)

# Тексты для проверки подписки (можно вынести в БД позже)
SUBSCRIBE_MESSAGE = (
    "Чтобы получить материал, подпишись на наш канал.\n\n"
    "После подписки нажми кнопку «Проверить подписку» ниже — материал придёт сюда.\n"
    "Не отправляй /start заново — только кнопка «Проверить подписку»."
)
SUBSCRIBE_BUTTON_TEXT = "Подписаться на канал"
CHECK_SUB_BUTTON_TEXT = "Проверить подписку"
NOT_SUBSCRIBED_YET = "Ты ещё не подписан на канал. Подпишись и нажми «Проверить подписку»."


def get_subscribe_keyboard() -> InlineKeyboardMarkup:
    url = f"https://t.me/{CHANNEL_USERNAME}" if CHANNEL_USERNAME else None
    if not url:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=SUBSCRIBE_BUTTON_TEXT, url=url)],
        [InlineKeyboardButton(text=CHECK_SUB_BUTTON_TEXT, callback_data="check_sub")],
    ])


async def is_channel_member(bot: Bot, user_id: int) -> bool:
    """Проверяет, подписан ли пользователь на канал."""
    if not CHANNEL_USERNAME:
        return True
    try:
        member = await bot.get_chat_member(chat_id=f"@{CHANNEL_USERNAME}", user_id=user_id)
        return member.status not in ("left", "kicked")
    except Exception:
        return False


async def get_text(session: AsyncSession, key: str) -> str:
    r = await session.execute(select(BotText.value).where(BotText.key == key))
    row = r.scalar_one_or_none()
    return row or ""


async def get_active_materials(session: AsyncSession):
    r = await session.execute(
        select(Material).where(Material.is_active == True).order_by(Material.sort_order, Material.id)
    )
    return list(r.scalars().all())


async def send_material(message: Message, material, session: AsyncSession):
    """Отправить один материал пользователю."""
    try:
        if material.file_id:
            if material.file_type == "photo":
                await message.answer_photo(material.file_id, caption=material.description or None)
            elif material.file_type == "video":
                await message.answer_video(material.file_id, caption=material.description or None)
            else:
                await message.answer_document(material.file_id, caption=material.description or None)
        elif material.file_path:
            path = UPLOADS_DIR / material.file_path
            if path.exists():
                name = material.name or path.stem
                if path.suffix and not name.lower().endswith(path.suffix.lower()):
                    name = name + path.suffix
                inp = FSInputFile(path, filename=name)
                if material.file_type == "photo":
                    await message.answer_photo(inp, caption=material.description or None)
                elif material.file_type == "video":
                    await message.answer_video(inp, caption=material.description or None)
                else:
                    await message.answer_document(inp, caption=material.description or None)
            else:
                logger.warning("Material file not found: %s", path)
        else:
            logger.warning("Material id=%s has no file_id and no file_path", getattr(material, "id", None))
    except Exception as e:
        logger.exception("Failed to send material id=%s: %s", getattr(material, "id", None), e)


async def give_material_and_register(message: Message, bot: Bot, *, user=None):
    """Выдать материал и зарегистрировать пользователя (общая логика после проверки подписки)."""
    if user is None:
        user = message.from_user
    sm = get_session_maker()
    async with sm() as session:
        r = await session.execute(select(User).where(User.telegram_id == user.id))
        db_user = r.scalar_one_or_none()

        welcome = await get_text(session, "welcome")
        welcome_photo_path = await get_text(session, "welcome_photo_path")
        welcome_photo_file_id = await get_text(session, "welcome_photo_file_id")
        before_material = await get_text(session, "before_material")
        after_material = await get_text(session, "after_material")

        is_new_user = False
        if not db_user:
            is_new_user = True
            db_user = User(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                subscribed_at=datetime.utcnow(),
                is_active=True,
                current_warmup_day=0,
            )
            session.add(db_user)
            await session.commit()
            await session.refresh(db_user)

        welcome_text = welcome or "Привет! Сейчас отправлю материал."
        if welcome_photo_file_id:
            await message.answer_photo(welcome_photo_file_id, caption=welcome_text)
        elif welcome_photo_path:
            path = UPLOADS_DIR / welcome_photo_path
            if path.exists():
                await message.answer_photo(FSInputFile(path), caption=welcome_text)
            else:
                await message.answer(welcome_text)
        else:
            await message.answer(welcome_text)

        # Материалы отправляем только после проверки подписки (при каждом /start или «Проверить подписку»)
        await message.answer(before_material or "Вот твой материал.")
        materials = await get_active_materials(session)
        logger.info("Sending %s materials to user %s", len(materials), user.id)
        for mat in materials:
            logger.info("Material id=%s file_path=%s file_id=%s", getattr(mat, "id", None), getattr(mat, "file_path", None), getattr(mat, "file_id", None))
            await send_material(message, mat, session)
        await message.answer(after_material or "Жди завтра первое сообщение из серии.")

        if is_new_user:
            db_user.current_warmup_day = 0
            await session.commit()
        else:
            if not db_user.is_active:
                db_user.is_active = True
                db_user.unsubscribed_at = None
                db_user.subscribed_at = datetime.utcnow()
                await session.commit()
            # Для уже подписавшихся — не дублируем «Снова привет», материал уже отправлен выше


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot):
    if not CHANNEL_USERNAME:
        await give_material_and_register(message, bot)
        return

    is_member = await is_channel_member(bot, message.from_user.id)
    if not is_member:
        kb = get_subscribe_keyboard()
        await message.answer(SUBSCRIBE_MESSAGE, reply_markup=kb)
        return

    await give_material_and_register(message, bot)


@router.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: CallbackQuery, bot: Bot):
    if not CHANNEL_USERNAME:
        await callback.answer()
        await give_material_and_register(callback.message, bot, user=callback.from_user)
        return

    is_member = await is_channel_member(bot, callback.from_user.id)
    if not is_member:
        await callback.answer(NOT_SUBSCRIBED_YET, show_alert=True)
        return

    await callback.answer("Подписка подтверждена!")
    await give_material_and_register(callback.message, bot, user=callback.from_user)
