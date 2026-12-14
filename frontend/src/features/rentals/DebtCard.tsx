import {useEffect, useRef, useState} from 'react';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {formatDecimal} from '../product/format';
import {formatReservationDate} from '../reservations/api';
import {debtError, getDebt, settleDebt} from './api';
import {beginDebtOperation, finishDebtOperation, getDebtOperation} from './operations';
import {PaymentState} from './PaymentState';
import type {Debt} from './types';

export function DebtCard({initial, listRefreshing, onBusy, onVerified}: {initial: Debt; listRefreshing: boolean;
  onBusy: (busy: boolean) => void; onVerified: () => void}) {
  const account = useAuth().user!.id;
  const [debt, setDebt] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState('');
  const safeButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {setDebt(initial); setError(''); setConfirming(false);}, [initial]);
  useEffect(() => {if (confirming) safeButton.current?.focus();}, [confirming]);
  const operation = getDebtOperation(account, debt.id);
  const waiting = operation?.outcome === 'sending' || operation?.outcome === 'pending';
  const canPay = debt.status === 'open' && debt.payment_status === 'failed'
    && !waiting && !error && !listRefreshing && !busy;

  function checkIdentity(row: Debt) {
    if (row.rental_id !== debt.rental_id || row.amount !== debt.amount) {
      throw new ApiError('invalid_debt_response', 'Данные долга изменились. Обновите список.');
    }
  }

  async function act(pay: boolean) {
    if (busy || listRefreshing || (pay && !canPay)) return;
    const attempt = pay ? beginDebtOperation(account, debt.id) : null;
    if (pay && !attempt) return;
    onBusy(true);
    setBusy(true);
    setConfirming(false);
    setError('');
    if (attempt) {
      try {
        const result = await settleDebt(debt.id, attempt.key);
        checkIdentity(result.debt);
        finishDebtOperation(account, debt.id, attempt, result.payment.status);
        setDebt(result.debt);
      } catch {
        finishDebtOperation(account, debt.id, attempt, 'unknown');
      }
    }
    try {
      const current = await getDebt(debt.id);
      checkIdentity(current);
      setDebt(current);
      // GET уточняет pending, но не связывает старый отказ с потерянным POST.
      const saved = getDebtOperation(account, debt.id);
      if (saved?.outcome === 'pending' && current.payment_status) {
        finishDebtOperation(account, debt.id, saved, current.payment_status);
      }
      onVerified();
    } catch (cause) {
      setError(debtError(cause));
    } finally {
      onBusy(false);
      setBusy(false);
    }
  }
  return <article className="rental-debt" id={`debt-${debt.id}`} aria-label={`Долг ${debt.id}`}>
    <h3>Аренда № {debt.rental_id}</h3>
    <p className="rental-muted">Долг № {debt.id}</p>
    <dl><div><dt>Сумма долга</dt><dd>{formatDecimal(debt.amount, false)} ₽</dd></div>
      <div><dt>Состояние долга</dt><dd>{debt.status === 'paid' ? 'Погашен' : 'Открыт'}</dd></div>
      <div><dt>Создан</dt><dd><time dateTime={debt.created_at}>{formatReservationDate(debt.created_at)}</time></dd></div>
      {debt.settled_at && <div><dt>Погашен</dt><dd><time dateTime={debt.settled_at}>{formatReservationDate(debt.settled_at)}</time></dd></div>}
    </dl>
    <PaymentState status={debt.payment_status}/>
    <p className="rental-muted">Оплата не изменяет состояние и длительность завершённой аренды.</p>
    {busy && <p role="status">Проверяем состояние долга…</p>}
    {error && <p role="alert" className="feedback error">{error}</p>}
    {operation?.outcome === 'unknown' && debt.status === 'open' && <p className="feedback">Исход предыдущего запроса неизвестен.
      Повтор запроса использует тот же идентификатор операции. Сначала проверьте состояние.</p>}
    <div className="rental-actions">
      <button type="button" className="secondary-button" disabled={busy || listRefreshing}
        onClick={() => void act(false)}>{busy ? 'Проверяем…' : 'Проверить состояние долга'}</button>
      {canPay && !confirming && <button type="button" onClick={() => setConfirming(true)}>
        {operation?.outcome === 'unknown' ? 'Повторить запрос погашения' : 'Погасить полностью'}</button>}
    </div>
    {confirming && <div className="rental-confirm" role="group" aria-label="Подтверждение полного погашения">
      <p>Подтвердите полное погашение: {formatDecimal(debt.amount, false)} ₽.</p>
      <p>Учебная тестовая оплата сохранённым платёжным средством. Реальных списаний нет.</p>
      <div className="rental-actions"><button ref={safeButton} type="button" className="secondary-button" disabled={busy}
        onClick={() => setConfirming(false)}>Не оплачивать</button>
        <button type="button" disabled={!canPay} onClick={() => void act(true)}>Подтвердить полное погашение</button></div>
    </div>}
  </article>;
}
