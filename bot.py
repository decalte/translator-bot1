
import os
import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from openai import AsyncOpenAI

# =========================
# CONFIGURATION
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = os.getenv("OPENAI_MODEL")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is not configured")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not configured")

if not MODEL:
    raise RuntimeError("OPENAI_MODEL is not configured")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

ai = AsyncOpenAI(
    api_key=OPENAI_API_KEY,
    timeout=60.0,
    max_retries=2
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =========================
# LANGUAGE DETECTION
# =========================

async def detect_language(text: str) -> str:

    response = await ai.responses.create(
        model=MODEL,
        instructions="""
определи основной язык текста.

возможные ответы:
ru — русский
uk — украинский
en — английский
other — другой язык

определи именно язык исходного текста.
верни только один код без объяснений.
""",
        input=text,
        max_output_tokens=10
    )

    result = response.output_text.strip().lower()

    if result not in ("ru", "uk", "en", "other"):
        raise ValueError("Не удалось определить язык")

    return result


# =========================
# TRANSLATION
# =========================

async def translate(text: str, target: str) -> str:

    languages = {
        "ru": "русский",
        "uk": "украинский",
        "en": "английский"
    }

    response = await ai.responses.create(
        model=MODEL,
        instructions=f"""
ты профессиональный переводчик.

переводи текст на {languages[target]}.

ОБЯЗАТЕЛЬНЫЕ ПРАВИЛА:

1. максимально точно сохраняй смысл оригинала.
2. учитывай контекст, сленг и сокращения.
3. сохраняй иронию, эмоции и интонацию.
4. используй естественный разговорный язык.
5. не делай перевод книжным или официальным.
6. не меняй смысл сообщений.
7. сохраняй эмодзи и пунктуацию.
8. не добавляй никаких объяснений.
9. не отвечай на вопросы из исходного текста.
10. всегда используй только маленькие буквы.
11. даже начало предложения пиши с маленькой буквы.
12. не добавляй вступления вроде «перевод:».

возвращай исключительно готовый перевод.
""",
        input=text,
        max_output_tokens=3000
    )

    result = response.output_text.strip()

    if not result:
        raise ValueError("Пустой ответ переводчика")

    return result.lower()


# =========================
# SEND LONG MESSAGES
# =========================

async def send_result(message: Message, text: str):

    limit = 4000

    for i in range(0, len(text), limit):
        await message.reply(
            text[i:i + limit]
        )


# =========================
# START COMMAND
# =========================

@dp.message(CommandStart())
async def start(message: Message):

    await message.answer(
        "привет! я твой персональный переводчик.\n\n"
        "🇺🇦 украинский → русский\n"
        "🇬🇧 английский → русский\n"
        "🇷🇺 русский → украинский / английский\n\n"
        "просто отправь мне сообщение."
    )


# =========================
# MESSAGE HANDLER
# =========================

@dp.message(F.text)
async def handle_message(message: Message):

    text = message.text.strip()

    if not text or text.startswith("/"):
        return

    if len(text) > 10000:
        await message.reply(
            "сообщение слишком длинное."
        )
        return

    try:

        await bot.send_chat_action(
            message.chat.id,
            "typing"
        )

        language = await detect_language(text)

        # RUSSIAN
        if language == "ru":

            keyboard = InlineKeyboardBuilder()

            keyboard.button(
                text="🇺🇦 украинский",
                callback_data="translate:uk"
            )

            keyboard.button(
                text="🇬🇧 английский",
                callback_data="translate:en"
            )

            keyboard.adjust(2)

            await message.reply(
                "выбери язык перевода:",
                reply_markup=keyboard.as_markup()
            )

        # UKRAINIAN / ENGLISH
        elif language in ("uk", "en"):

            result = await translate(text, "ru")

            await send_result(message, result)

        else:

            await message.reply(
                "поддерживаются только русский, "
                "украинский и английский."
            )

    except Exception as error:

        logger.exception("Translation error: %s", error)

        await message.reply(
            "не удалось выполнить перевод. "
            "попробуй немного позже."
        )


# =========================
# BUTTON HANDLER
# =========================

@dp.callback_query(F.data.startswith("translate:"))
async def translate_callback(callback: CallbackQuery):

    original = callback.message.reply_to_message

    if not original or not original.text:
        await callback.answer(
            "исходный текст не найден."
        )
        return

    # проверяем автора исходного сообщения
    if original.from_user.id != callback.from_user.id:
        await callback.answer(
            "эта кнопка предназначена для автора сообщения."
        )
        return

    target = callback.data.split(":")[1]

    if target not in ("uk", "en"):
        await callback.answer("неизвестный язык")
        return

    await callback.answer("перевожу...")

    try:

        result = await translate(
            original.text,
            target
        )

        await callback.message.edit_text(result)

    except Exception as error:

        logger.exception("Callback error: %s", error)

        await callback.message.edit_text(
            "не удалось выполнить перевод."
        )


# =========================
# ERROR HANDLER
# =========================

@dp.errors()
async def error_handler(event):

    logger.exception(
        "Unexpected bot error",
        exc_info=event.exception
    )

    return True


# =========================
# RUN BOT
# =========================

async def main():

    logger.info("translator bot started")

    await bot.delete_webhook(
        drop_pending_updates=True
    )

    await dp.start_polling(bot)


if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logger.info("bot stopped")

    finally:
        asyncio.run(bot.session.close())
