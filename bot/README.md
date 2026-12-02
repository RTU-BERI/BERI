# Каркас AC-P4

Здесь пока нет запускаемого бота или handlers. AC-P4 реализует их по
[общему контракту](../docs/academic-contracts.md), только через Backend HTTP API.
Python 3.13; отдельное окружение: `python3.13 -m venv bot/.venv`, затем
`bot/.venv/bin/python -m pip install -r bot/requirements.txt`.
Скопировать `.env.example` в локальный `.env`. TELEGRAM_BOT_TOKEN принадлежит
только процессу бота, не Django. Не запускать фиктивное polling/уведомления.
