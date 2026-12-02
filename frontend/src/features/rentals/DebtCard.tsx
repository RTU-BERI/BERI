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
  onBusy: (id: string, busy: boolean) => void; onVerified: () => void}) {
  const auth = useAuth();
  const account = auth.user!.id;
  const [debt, setDebt] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [verified, setVerified] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const pending = useRef(false);
  const mounted = useRef(false);
  const safeButton = useRef<HTMLButtonElement>(null);
  const payButton = useRef<HTMLButtonElement>(null);
  const checkButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {mounted.current = true; return () => {mounted.current = false; onBusy(initial.id, false);};}, [initial.id, onBusy]);
  useEffect(() => {setDebt(initial); setVerified(true); setConfirming(false);}, [initial]);
  useEffect(() => {if (confirming) safeButton.current?.focus();}, [confirming]);
  const operation = getDebtOperation(account, debt.id);
  const waiting = debt.payment_status === 'pending' || operation?.outcome === 'sending' || operation?.outcome === 'pending';
  const canPay = debt.status === 'open' && debt.payment_status === 'failed' && !waiting && verified && !listRefreshing && !busy;

  function lock(value: boolean) {pending.current = value; setBusy(value); onBusy(debt.id, value);}
  async function check() {
    const current = await getDebt(debt.id);
    if (!mounted.current) return;
    if (current.rental_id !== debt.rental_id || current.amount !== debt.amount) throw new ApiError('invalid_debt_response', 'Данные долга изменились. Обновите список.');
    setDebt(current); setVerified(true); onVerified();
    // A definitive GET can resolve a pending attempt; unknown requests keep their key
    // until their own POST receives a validated terminal result.
    const saved = getDebtOperation(account, debt.id);
    if (saved && saved.outcome !== 'unknown' && saved.outcome !== 'sending' && current.payment_status !== null) {
      finishDebtOperation(account, debt.id, saved, current.payment_status);
    }
  }
  async function act(pay: boolean) {
    if (pending.current || listRefreshing || (pay && !canPay)) return;
    const attempt = pay ? beginDebtOperation(account, debt.id) : null;
    if (pay && !attempt) return;
    lock(true); setError(null); setNotice(null); setConfirming(false); setVerified(false);
    try {
      if (attempt) {
        try {
          const result = await settleDebt(debt.id, attempt.key);
          if (result.debt.rental_id !== debt.rental_id || result.debt.amount !== debt.amount) throw new ApiError('invalid_debt_response', 'Несовпадение данных долга.');
          finishDebtOperation(account, debt.id, attempt, result.payment.status);
          if (!mounted.current) return;
          setDebt(result.debt);
          setNotice('Ответ получен. Проверяем актуальное состояние долга.');
        } catch (e) {
          finishDebtOperation(account, debt.id, attempt, 'unknown');
          if (!mounted.current) return;
          setNotice('Результат запроса погашения не подтверждён. Проверяем состояние; новая оплата автоматически не запускается.');
          if (e instanceof ApiError && [401, 403].includes(e.status)) void auth.refresh();
        }
      }
      await check();
      if (mounted.current && attempt) setNotice('Состояние долга проверено по данным сервера.');
    } catch (e) {
      if (!mounted.current) return;
      setVerified(false); setError(debtError(e));
      if (e instanceof ApiError && [401, 403].includes(e.status)) void auth.refresh();
    } finally {
      if (mounted.current) {
        lock(false);
        if (pay) requestAnimationFrame(() => checkButton.current?.focus());
      }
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
    {!verified && <p className="feedback">Актуальное состояние ещё не проверено. Погашение недоступно до обновления.</p>}
    {notice && <p role="status" className="feedback">{notice}</p>}
    {error && <p role="alert" className="feedback error">{error}</p>}
    {operation?.outcome === 'unknown' && debt.status === 'open' && <p className="feedback">Исход предыдущего запроса неизвестен.
      Повтор запроса использует тот же идентификатор операции. Сначала проверьте состояние.</p>}
    <div className="rental-actions">
      <button ref={checkButton} type="button" className="secondary-button" disabled={busy || listRefreshing}
        onClick={() => void act(false)}>{busy ? 'Проверяем…' : 'Проверить состояние долга'}</button>
      {canPay && !confirming && <button ref={payButton} type="button" onClick={() => setConfirming(true)}>
        {operation?.outcome === 'unknown' ? 'Повторить запрос погашения' : 'Погасить полностью'}</button>}
    </div>
    {confirming && <div className="rental-confirm" role="group" aria-label="Подтверждение полного погашения">
      <p>Подтвердите полное погашение: {formatDecimal(debt.amount, false)} ₽.</p>
      <p>Учебная тестовая оплата сохранённым платёжным средством. Реальных списаний нет.</p>
      <div className="rental-actions"><button ref={safeButton} type="button" className="secondary-button" disabled={busy}
        onClick={() => {setConfirming(false); requestAnimationFrame(() => payButton.current?.focus());}}>Не оплачивать</button>
        <button type="button" disabled={!canPay} onClick={() => void act(true)}>Подтвердить полное погашение</button></div>
    </div>}
  </article>;
}
