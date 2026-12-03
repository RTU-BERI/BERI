"""ReportLab templates using only stored historical snapshots and Decimal."""
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
from threading import RLock
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from .errors import DocumentError
from .events import validate_event

_FONT_LOCK = RLock()
TITLES = {
    "contract": "Договор аренды",
    "initial_receipt": "Подтверждение первоначальной тестовой оплаты",
    "extension_agreement": "Дополнительное соглашение о продлении аренды",
    "extension_receipt": "Подтверждение тестовой оплаты продления",
}
DISCLAIMER = "Учебный образец. Не является юридически подписанным документом."


def _font_path():
    configured = getattr(settings, "AC_DOCUMENT_FONT", "") or os.environ.get("AC_DOCUMENT_FONT", "")
    candidates = [configured] if configured else [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return str(Path(candidate).resolve())
    raise DocumentError("font_unavailable")


@lru_cache(maxsize=8)
def _register_font(path):
    import hashlib
    name = "AC-" + hashlib.sha256(path.encode()).hexdigest()[:16]
    with _FONT_LOCK:
        font = TTFont(name, path)
        if any(ord(c) not in font.face.charToGlyph for c in "АЯЁаяё№"):
            raise DocumentError("font_unavailable")
        pdfmetrics.registerFont(font)
    return name


def text(value):
    value = str(value)
    # Stored text must never become ReportLab markup or layout control characters.
    value = "".join(c for c in value if c in "\n\t" or ord(c) >= 32)
    return escape(value).replace("\n", "<br/>")


def date(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise DocumentError("invalid_event")
    return value.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M:%S") + " (Europe/Moscow, UTC+03:00)"


def money(value):
    if not isinstance(value, Decimal) or not value.is_finite() or value != value.quantize(Decimal("0.01")):
        raise DocumentError("invalid_event")
    return f"{value:.2f} RUB"


def render_pdf(*, payment, document_type, number):
    validate_event(payment, document_type)
    font = _register_font(_font_path())
    body = ParagraphStyle("body", fontName=font, fontSize=10, leading=13, spaceAfter=4,
                          textColor=colors.HexColor("#203044"), splitLongWords=True)
    title = ParagraphStyle("title", parent=body, fontSize=19, leading=25, spaceAfter=17)
    heading = ParagraphStyle("heading", parent=body, fontSize=12, leading=16, spaceBefore=8, spaceAfter=6, keepWithNext=True)
    note = ParagraphStyle("note", parent=body, fontSize=9, leading=13, textColor=colors.HexColor("#566578"))
    story = []

    def p(value, style=body):
        story.append(Paragraph(text(value), style))

    def field(label, value):
        p(f"{label}: {value}")

    def parties(contract):
        lessor, party, item = contract.lessor_snapshot, contract.party_snapshot, contract.item_snapshot
        p("Стороны договора", heading)
        for label, key in (("Арендодатель", "name"), ("Адрес арендодателя", "address"), ("ИНН арендодателя", "inn")):
            field(label, lessor[key])
        if contract.party_type == "individual":
            field("Арендатор (ФЛ)", party["full_name"])
            field("Адрес арендатора", party["address"]["value"])
        elif contract.party_type == "organization":
            for label, key in (("Арендатор (ЮЛ)", "name"), ("ИНН", "inn"), ("КПП", "kpp"),
                               ("ОГРН", "ogrn"), ("Юридический адрес", "legal_address"),
                               ("Представитель", "representative_name")):
                field(label, party[key])
        else:
            raise DocumentError("invalid_event")
        field("Телефон арендатора", party["phone"])
        p("Предмет аренды и пункт выдачи", heading)
        for label, key in (("Товар", "product_name"), ("Пункт выдачи", "pickup_point_name"), ("Адрес пункта выдачи", "pickup_point_address")):
            field(label, item[key])

    contract = payment.contract
    p("БЕРИ / УЧЕБНЫЕ ДОКУМЕНТЫ", note)
    p(TITLES[document_type], title)
    field("Номер документа", number)
    field("Номер договора", contract.number)
    if document_type == "contract":
        field("Дата заключения", date(contract.created_at))
        parties(contract)
        p("Первоначальный период аренды", heading)
        field("Продолжительность, дней", contract.original_duration_days)
        field("Начало аренды", date(contract.planned_start_at))
        field("Первоначальное окончание аренды", date(contract.planned_end_at))
        field("Зафиксированная ставка за час", money(contract.hourly_rate_applied))
        field("Стоимость первоначального периода", money(contract.initial_amount))
        p("Период начинается в момент создания договора. Задержка получения товара не сдвигает срок аренды.")
        p("Получение и возврат", heading)
        p("Товар получают и возвращают в одном и том же указанном пункте выдачи. Получение и возврат оформляет сотрудник после осмотра товара.")
    elif document_type == "extension_agreement":
        extension = payment.extension
        field("Номер дополнительного соглашения", number)
        field("Идентификатор продления", extension.pk)
        field("Дата оформления (применения продления)", date(extension.applied_at))
        parties(contract)
        p("Изменение срока аренды", heading)
        field("Прежнее окончание аренды", date(extension.old_end_at))
        field("Новое окончание аренды", date(extension.proposed_end_at))
        field("Продолжительность продления, дней", extension.duration_days)
        field("Стоимость продления", money(extension.amount))
        p("Остальные условия первоначального договора сохраняются. Получение и возврат выполняются в первоначальном пункте выдачи.")
    p("Подтверждённая тестовая оплата", heading)
    field("Назначение", "Первоначальная аренда" if payment.purpose == "initial" else "Продление аренды")
    field("Дата успешной оплаты", date(payment.resolved_at))
    field("Сумма", money(payment.amount))
    field("Идентификатор платёжной операции", payment.pk)
    field("Результат оплаты", "Успешно (succeeded), тестовая операция")
    if payment.extension_id and document_type != "extension_agreement":
        field("Идентификатор продления", payment.extension_id)
    note_start = len(story)
    story.append(Spacer(1, 8 * mm))
    p(DISCLAIMER, note)
    if document_type.endswith("receipt"):
        p("Учебный образец. Не является кассовым чеком", note)
    else:
        p("Подписи, печати и электронная подпись настоящим образцом не удостоверяются.", note)
    story[note_start:] = [KeepTogether(story[note_start:])]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#cbd5e1"))
        canvas.line(22*mm, 20*mm, A4[0]-22*mm, 20*mm)
        canvas.setFont(font, 8)
        canvas.drawString(22*mm, 15*mm, "БЕРИ | Учебный образец")
        canvas.drawRightString(A4[0]-22*mm, 15*mm, f"Страница {doc.page}")
        canvas.restoreState()

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=22*mm, rightMargin=22*mm,
                            topMargin=20*mm, bottomMargin=27*mm, invariant=1,
                            title=TITLES[document_type], author="БЕРИ (учебный проект)")
    doc.build(story, onFirstPage=footer, onLaterPages=footer, canvasmaker=Canvas)
    return output.getvalue()
