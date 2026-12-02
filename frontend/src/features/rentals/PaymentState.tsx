import type {PaymentStatus} from './types';

export function PaymentState({status}: {status: PaymentStatus | null}) {
  const messages = {
    pending: 'Ожидается результат тестовой оплаты. Новая попытка недоступна до подтверждения сервера.',
    succeeded: 'Тестовая оплата подтверждена сервером.',
    failed: 'Тестовая оплата отклонена. Подробная причина отказа недоступна.',
  };
  return <p className="feedback" role="status">{status === null ? 'Сведения о результате оплаты недоступны.' : messages[status]}</p>;
}
