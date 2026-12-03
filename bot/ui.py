"""Plain-text Russian UI. Callbacks carry opaque UUIDs, never amounts or tokens."""

import asyncio
from datetime import datetime
from decimal import Decimal
import logging
from uuid import UUID
from zoneinfo import ZoneInfo
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from .backend import BackendError

logger = logging.getLogger(__name__)


def date(value):
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.utcoffset() is None:
        raise ValueError("invalid_backend_date")
    return (
        moment.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M")
        + " (Europe/Moscow, UTC+03:00)"
    )


def money(value):
    amount = Decimal(value)
    if (
        not amount.is_finite()
        or amount < 0
        or amount != amount.quantize(Decimal(".01"))
    ):
        raise ValueError("invalid_backend_amount")
    return f"{amount:.2f} RUB"


def buttons(*pairs):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=data)]
            for label, data in pairs
        ]
    )


MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Мои договоры"), KeyboardButton(text="Продлить аренду")],
        [KeyboardButton(text="Мои документы"), KeyboardButton(text="Помощь")],
    ],
    resize_keyboard=True,
)


class Controller:
    def __init__(self, bot, backend, *, sleep=asyncio.sleep):
        self.bot, self.backend, self.sleep = bot, backend, sleep

    async def send(self, chat_id, text, **kwargs):
        return await self.bot.send_message(chat_id, text, parse_mode=None, **kwargs)

    async def contracts(self, user_id, chat_id, *, mode="contracts"):
        rows = await self.backend.user("contracts/", user_id, chat_id)
        if not rows:
            await self.send(chat_id, "У вас пока нет договоров.", reply_markup=MENU)
        for row in rows:
            identifier = UUID(row["id"]).hex
            pairs = [("Получить документы", "docs:" + identifier)]
            if row["can_extend"]:
                pairs.insert(0, ("Продлить аренду", "quote:" + identifier))
            if mode == "extend" and not row["can_extend"]:
                continue
            await self.send(
                chat_id,
                f"Договор {row['number']}\nТовар: {str(row['product_name'])[:500]}\n"
                f"Статус: {row['status']}\nСрок до: {date(row['current_end_at'])}\n"
                f"Первоначальный срок: {row['original_duration_days']} дней\nОплачено: {money(row['total_paid_amount'])}",
                reply_markup=buttons(*pairs),
            )
        if mode == "extend" and not any(row["can_extend"] for row in rows):
            await self.send(chat_id, "Сейчас нет договоров, которые можно продлить.")

    async def show_documents(
        self, user_id, chat_id, contract_id, *, payment_id=None, poll=False
    ):
        sent = set()
        for attempt in range(3 if poll else 1):
            result = await self.backend.user(
                "documents/", user_id, chat_id, contract_id=str(contract_id)
            )
            rows = [
                d
                for d in result["documents"]
                if payment_id is None or d["payment_id"] == str(payment_id)
            ]
            if payment_id:
                for document in rows:
                    if document["id"] not in sent:
                        await self.send_pdf(user_id, chat_id, document["id"])
                        sent.add(document["id"])
            else:
                for document in rows:
                    await self.send(
                        chat_id,
                        f"{document['type']}\n{document['number']}",
                        reply_markup=buttons(
                            ("Скачать PDF", "pdf:" + UUID(document["id"]).hex)
                        ),
                    )
            if not result["pending_types"]:
                if not rows:
                    await self.send(
                        chat_id, "Готовых документов по этой операции пока нет."
                    )
                return
            if attempt == 0:
                await self.send(
                    chat_id,
                    "Документы формируются. Вы можете получить их немного позже.",
                    reply_markup=buttons(
                        ("Получить документы", "docs:" + UUID(str(contract_id)).hex)
                    ),
                )
            if poll and attempt < 2:
                await self.sleep(30)

    async def send_pdf(self, user_id, chat_id, document_id):
        identifier = UUID(str(document_id))
        content = await self.backend.user(
            "documents/download/", user_id, chat_id, document_id=str(identifier)
        )
        await self.bot.send_document(
            chat_id,
            BufferedInputFile(content, filename=f"document-{identifier}.pdf"),
            caption="Учебный документ БЕРИ",
            parse_mode=None,
        )

    async def payment(self, user_id, chat_id, payment):
        status = payment["status"]
        if status == "succeeded":
            await self.send(
                chat_id,
                "Операция тестовой оплаты успешна. Текущий срок аренды: "
                + date(payment["current_end_at"]),
            )
            try:
                await self.show_documents(
                    user_id,
                    chat_id,
                    payment["contract_id"],
                    payment_id=payment["id"],
                    poll=True,
                )
            except BackendError:
                await self.send(
                    chat_id,
                    "Продление подтверждено. Документы временно недоступны; повторите только получение PDF.",
                    reply_markup=buttons(
                        (
                            "Получить документы",
                            "docs:" + UUID(payment["contract_id"]).hex,
                        )
                    ),
                )
        elif status == "failed":
            await self.send(
                chat_id,
                "Тестовая оплата не прошла. Срок по этой операции не изменился. Для новой попытки выберите продление и подтвердите новое предложение.",
            )
        elif status == "pending":
            await self.send(
                chat_id,
                "Результат оплаты ещё не подтверждён. Новая оплата не запускается.",
                reply_markup=buttons(
                    ("Проверить статус", "pay:" + UUID(payment["contract_id"]).hex)
                ),
            )
        else:
            raise BackendError("invalid_response")

    async def message(self, event):
        if (
            not event.from_user
            or event.from_user.is_bot
            or event.chat.type != "private"
            or event.chat.id != event.from_user.id
        ):
            return
        user_id, chat_id = event.from_user.id, event.chat.id
        command = (event.text or "").split(maxsplit=1)
        try:
            if command and command[0].split("@")[0] == "/start" and len(command) == 2:
                await self.backend.user(
                    "link/consume/", user_id, chat_id, token=command[1]
                )
                await self.send(
                    chat_id, "Telegram привязан к аккаунту БЕРИ.", reply_markup=MENU
                )
            elif event.text in (
                "Мои договоры",
                "/contracts",
                "Мои документы",
                "/documents",
                "Продлить аренду",
            ):
                await self.contracts(
                    user_id,
                    chat_id,
                    mode="extend" if event.text == "Продлить аренду" else "contracts",
                )
            else:
                await self.send(
                    chat_id,
                    "БЕРИ: сначала войдите на сайт и получите ссылку привязки Telegram. "
                    "Меню позволяет читать договоры, явно подтверждать продление и получать учебные PDF. "
                    "Оплата только тестовая. Получение и возврат — в исходном пункте выдачи.",
                    reply_markup=MENU,
                )
        except BackendError:
            await self.send(
                chat_id,
                "Backend недоступен или доступ не разрешён. Проверьте привязку на сайте и повторите запрос.",
            )

    async def callback(self, event):
        message = event.message
        if (
            not message
            or not event.from_user
            or event.from_user.is_bot
            or message.chat.type != "private"
            or message.chat.id != event.from_user.id
        ):
            return
        user_id, chat_id = event.from_user.id, message.chat.id
        await event.answer()
        if event.data == "cancel":
            await self.send(
                chat_id, "Продление не подтверждено. Новая оплата не запущена."
            )
            return
        try:
            prefix, raw = (event.data or "").split(":", 1)
            identifier = UUID(hex=raw)
            if len(raw) != 32 or prefix not in {"quote", "ext", "docs", "pdf", "pay"}:
                raise ValueError("invalid_callback")
        except ValueError:
            await self.send(chat_id, "Кнопка недействительна. Откройте меню заново.")
            return
        try:
            if prefix == "quote":
                quote = await self.backend.user(
                    "extension-quote/", user_id, chat_id, contract_id=str(identifier)
                )
                await self.send(
                    chat_id,
                    f"Продление аренды\nТекущий срок: {date(quote['expected_current_end_at'])}\n"
                    f"Первоначальный срок и продолжительность продления: {quote['duration_days']} дней\n"
                    f"Новый срок: {date(quote['new_end_at'])}\nСтоимость: {money(quote['amount'])}\n"
                    "Подтвердите тестовую оплату продления.",
                    reply_markup=buttons(
                        (
                            "Подтвердить продление",
                            "ext:" + UUID(quote["action_id"]).hex,
                        ),
                        ("Отказаться", "cancel"),
                    ),
                )
            elif prefix == "ext":
                result = await self.backend.user(
                    "extend/", user_id, chat_id, action_id=str(identifier)
                )
                await self.payment(user_id, chat_id, result)
            elif prefix == "docs":
                await self.show_documents(user_id, chat_id, identifier)
            elif prefix == "pdf":
                await self.send_pdf(user_id, chat_id, identifier)
            elif prefix == "pay":
                rows = await self.backend.user(
                    "payments/", user_id, chat_id, contract_id=str(identifier)
                )
                if rows:
                    await self.payment(user_id, chat_id, rows[0])
                else:
                    await self.send(chat_id, "Сохранённых платёжных операций пока нет.")
        except BackendError:
            text = "Не удалось получить подтверждённый результат. Проверьте привязку и состояние операции."
            markup = (
                buttons(("Проверить ту же операцию", "ext:" + identifier.hex))
                if prefix == "ext"
                else None
            )
            await self.send(chat_id, text, reply_markup=markup)
