import argparse
import asyncio
import logging
import sys
from aiogram import Bot, Dispatcher, Router
from aiogram.client.session.aiohttp import AiohttpSession
from .backend import BackendClient
from .config import load_settings
from .privacy import configure_logging
from .ui import Controller
from .scheduler import run
from .polling_lock import polling_lock


def arguments():
    parser = argparse.ArgumentParser(
        description="БЕРИ Telegram: long polling or notification scheduler"
    )
    parser.add_argument("--scheduler", action="store_true")
    parser.add_argument("--once", action="store_true")
    return parser.parse_args()


async def main(args):
    settings = load_settings()
    configure_logging()
    backend = BackendClient(settings)
    session = AiohttpSession(timeout=10)
    try:
        bot = Bot(settings.telegram_token, session=session)
        if args.scheduler:
            await run(bot, backend, once=args.once)
        else:
            with polling_lock(settings.telegram_token):
                controller = Controller(bot, backend)
                router = Router()
                router.message.register(controller.message)
                router.callback_query.register(controller.callback)

                @router.errors()
                async def safe_error(event):
                    logging.getLogger("bot.handlers").warning("handler_failed")
                    return True

                dispatcher = Dispatcher()
                dispatcher.include_router(router)
                # Readiness is emitted only after the shared kernel lock and
                # a genuine Telegram identity request; no update is consumed.
                await bot.get_me()
                print("bot_polling_ready", flush=True)
                await dispatcher.start_polling(
                    bot,
                    allowed_updates=["message", "callback_query"],
                    polling_timeout=10,
                    tasks_concurrency_limit=16,
                    close_bot_session=False,
                )
    finally:
        await backend.close()
        await session.close()


if __name__ == "__main__":
    try:
        args = arguments()
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
    except Exception:
        print(
            "bot_startup_failed: проверьте локальную конфигурацию и доступность сервисов.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
