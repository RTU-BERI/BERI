# Только синтетические тестовые DTO

Эти JSON предназначены для тестов P4/P6; не runtime API, не seeds и не доказательство
реальной оплаты, DaData, Telegram или PDF. Данные вымышлены, номер зарезервирован
для примеров. Значения курсов не подставляются. Файлы — независимые примеры wire DTO,
а не единый снимок БД; extension quote предполагает уже active договор.
Contract/Payment/Extension — по [общему контракту](../../docs/academic-contracts.md).
Тестовые БД-фабрики: backend/apps/academic_test_support.py, только test_* PostgreSQL.
Party/lessor snapshots НЕ входят в безопасный Telegram Contract DTO: P4 удаляет их
на сервисной границе. Не отправлять полный contract-paid.json в бот.
