import {useState} from 'react';
import {api} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {formatDecimal} from '../product/format';
import type {Debt, Settlement} from './types';

const attempts = new Map<string, string>();
export const clearDebtOperations = () => attempts.clear();

export function DebtCard({debt, refresh, disabled, onPaying}: {
  debt: Debt; refresh: () => Promise<boolean>; disabled: boolean; onPaying: (value: boolean) => void;
}) {
  const key = useAuth().user!.id + '/' + debt.id;
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const retry = attempts.has(key);
  const canPay = debt.status === 'open' && debt.payment_status === 'failed';

  async function pay() {
    if (!canPay || busy || disabled) return;
    onPaying(true);
    setBusy(true);
    setConfirm(false);
    const id = attempts.get(key) ?? 'debt:' + crypto.randomUUID();
    attempts.set(key, id);
    try {
      const result = await api<Settlement>('/api/debts/' + debt.id + '/settle/', 'POST', {idempotency_key: id});
      if (result.debt.id === debt.id && result.payment.amount === debt.amount && result.payment.status) {
        attempts.delete(key);
      }
    } catch {
      // Сохраняем исходный ключ до достоверного ответа. Перед повтором перечитываем историю.
    }
    await refresh();
    setBusy(false);
    onPaying(false);
  }

  return <article className="rental-debt" id={'debt-' + debt.id} aria-label={'Долг ' + debt.id}>
    <h3>Долг по аренде № {debt.rental_id}</h3>
    <p>{formatDecimal(debt.amount, false)} ₽ · <strong>{debt.status === 'paid' ? 'Погашен' : 'Открыт'}</strong></p>
    {debt.payment_status === 'pending' && <p>Ожидается результат. Повторная оплата недоступна.</p>}
    {canPay && retry && !busy && <p role="alert">Исход предыдущего запроса неизвестен. Повтор использует тот же ключ.</p>}
    {canPay && (confirm ? <div className="rental-confirm">
      <p>Будет использовано учебное средство этой аренды. Реального списания нет.</p>
      <button disabled={disabled} onClick={pay}>Подтвердить полное погашение</button>
      <button onClick={() => setConfirm(false)}>Назад</button>
    </div> : <button disabled={busy || disabled} onClick={() => setConfirm(true)}>
      {retry ? 'Повторить запрос погашения' : 'Погасить полностью'}</button>)}
  </article>;
}
