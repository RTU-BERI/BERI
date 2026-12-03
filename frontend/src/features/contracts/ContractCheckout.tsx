import {useCallback, useEffect, useRef, useState} from 'react';
import {Link, useNavigate} from 'react-router-dom';
import {useAuth} from '../auth/AuthProvider';
import type {PickupPoint, ProductDetail} from '../product/types';
import {ApiError} from '../../shared/api/client';
import {exchangeRates} from '../integrations/api';
import type {Rates} from '../integrations/api';
import {contractError, createContract, listContracts, money, quoteContract} from './api';
import type {CreateInput, Quote} from './api';
import {ContractAccess} from './ContractAccess';
import {PartyForm} from './PartyForm';
import type {Party} from './PartyForm';
import {clearCreation, markCreation, operationEpoch, unfinishedCreation, rememberedCreation, rememberCreation} from './operations';
import './contracts.css';

function Checkout({product, point, account, onLock}: {product: ProductDetail; point: PickupPoint; account: string; onLock: (v: boolean) => void}) {
  const auth = useAuth(); const navigate = useNavigate();
  const [days, setDays] = useState('1'); const [quote, setQuote] = useState<Quote | null>(null); const [revision, setRevision] = useState(0);
  const [rates, setRates] = useState<Rates | null>(null); const [fxError, setFxError] = useState(''); const [error, setError] = useState('');
  const [party, setParty] = useState<Party | null>(null); const [partyRevision, setPartyRevision] = useState(0);
  const [accepted, setAccepted] = useState(false); const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(false);
  const [unknown, setUnknown] = useState(() => !!unfinishedCreation(account)); const [reconciled, setReconciled] = useState(false);
  const payload = useRef<CreateInput | null>(rememberedCreation(account)); const sending = useRef(false); const alive = useRef(true);
  const onParty = useCallback((v: Party | null) => setParty(v), []);
  useEffect(() => {alive.current = true; return () => {alive.current = false; onLock(false);};}, [onLock]);
  useEffect(() => {
    let active = true; setQuote(null); setRates(null); setAccepted(false); setError(''); setFxError('');
    const duration = Number(days);
    if (!/^\d+$/.test(days) || !Number.isSafeInteger(duration) || duration < 1 || duration > 365) {setLoading(false); return;}
    setLoading(true);
    const timer = window.setTimeout(() => {
      quoteContract({product_id: product.id, pickup_point_id: point.id, duration_days: duration}).then(data => {
        if (!active) return; setQuote(data); setLoading(false);
        exchangeRates(data.initial_amount).then(v => {if (active) setRates(v);}).catch(() => {if (active) setFxError('Курсы валют сейчас недоступны. Оплата производится в рублях.');});
      }).catch(e => {if (active) {setError(contractError(e)); setLoading(false);}});
    }, 300);
    return () => {active = false; window.clearTimeout(timer);};
  }, [product.id, point.id, days, revision]);
  async function send() {
    if (sending.current) return;
    if (!payload.current) {
      if (!quote || !party || !accepted || !quote.available_count || party.validUntil <= Date.now() || unknown) return;
      payload.current = {...{product_id: quote.product_id, pickup_point_id: quote.pickup_point_id, duration_days: quote.duration_days},
        party_type: party.type, party_input: {...party.input}, creation_key: crypto.randomUUID(), expected_initial_amount: quote.initial_amount};
      rememberCreation(account, payload.current);
    }
    const epoch = operationEpoch();
    try {markCreation(account, payload.current.creation_key);} catch (e) {setError(e instanceof Error ? e.message : 'Не удалось сохранить ключ.'); return;}
    sending.current = true; setBusy(true); onLock(true); setError(''); setUnknown(true);
    try {
      const contract = await createContract(payload.current);
      clearCreation(account, epoch);
      if (alive.current && operationEpoch() === epoch) navigate(`/my-contracts/${contract.id}`);
    } catch (e) {
      if (!alive.current || operationEpoch() !== epoch) return;
      setError(contractError(e));
      // Transport, 5xx, and unreadable success responses remain uncertain. Exact retry only.
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
        clearCreation(account, epoch); payload.current = null; setUnknown(false);
        if (e.status === 409) {setQuote(null); setAccepted(false);}
        if (e.status === 400) {setParty(null); setPartyRevision(v => v + 1);}
      }
    } finally {sending.current = false; if (alive.current) {setBusy(false); onLock(false);}}
  }
  async function reconcile() {
    setBusy(true); setError('');
    try {await listContracts(); if (alive.current) setReconciled(true);}
    catch (e) {if (alive.current) setError(contractError(e));}
    finally {if (alive.current) setBusy(false);}
  }
  return <section className="contract-checkout" aria-labelledby="checkout-title"><h2 id="checkout-title">Договорная аренда</h2>
    {unknown ? <div className="feedback"><p>Результат оформления требует проверки. Не создавайте второй договор, пока не проверите список.</p>
      <Link to="/my-contracts">Проверить мои договоры</Link>
      {payload.current ? <><p>Прежний запрос: товар №{payload.current.product_id}, ПВ №{payload.current.pickup_point_id}, {payload.current.duration_days} дн., {money(payload.current.expected_initial_amount)}.</p><button disabled={busy} onClick={() => void send()}>Повторить прежний запрос оформления</button></> : <>
        <p>После перезагрузки анкета удалена. Точный повтор невозможен: сначала загрузите список и убедитесь, что договор не создан.</p>
        <button disabled={busy} onClick={() => void reconcile()}>Сверить список договоров</button>
        {reconciled && <button disabled={busy} onClick={() => {clearCreation(account, operationEpoch()); setUnknown(false); setAccepted(false);}}>Я проверила список: начать новое оформление</button>}
      </>}
    </div> : <>
      <label>Срок аренды, дней<input type="number" min="1" max="365" step="1" value={days} disabled={busy} onChange={e => {setQuote(null); setRates(null); setAccepted(false); setDays(e.target.value);}}/></label>
      {(!/^\d+$/.test(days) || Number(days) < 1 || Number(days) > 365) && <p role="alert">Введите целое число от 1 до 365.</p>}
      {loading && <p role="status">Рассчитываем стоимость на сервере…</p>}
      {quote && <div className="feedback"><p>Период: {quote.duration_days} дн. · Тариф: {money(quote.hourly_rate_applied)}/час</p><p>Итого: <strong>{money(quote.initial_amount)}</strong></p><p>Доступно для оформления: {quote.available_count}</p>
        {rates && <><p>Справочно: {rates.equivalents.USD} USD · {rates.equivalents.EUR} EUR</p><p>Курс ЦБ на {rates.rate_date}{rates.stale ? ' · устаревшие данные из кеша' : ''}.</p>{rates.rates.map(row => <p key={row.currency}>{row.nominal} {row.currency} = {row.value_rub} RUB</p>)}</>}
        {fxError && <p role="status">{fxError}</p>}{quote.available_count === 0 && <p role="status">Нет свободных экземпляров. Выберите другой пункт выдачи.</p>}
      </div>}
      <button type="button" disabled={busy || loading} onClick={() => setRevision(v => v + 1)}>Рассчитать стоимость снова</button>
      {quote && quote.available_count > 0 && <>
        <PartyForm key={partyRevision} phone={auth.user?.phone ?? ''} disabled={busy} onChange={onParty}/>
        <p>Срок начинается при создании договора на сервере. Один день — 24 часа. Задержка выдачи не переносит окончание. Первоначальная цена фиксируется в договоре. Верните товар в тот же пункт выдачи.</p>
        <p>Учебная тестовая предоплата без настоящего списания. Оплата — после создания договора.</p>
        <label className="contract-check"><input type="checkbox" checked={accepted} disabled={busy} onChange={e => setAccepted(e.target.checked)}/>Подтверждаю срок, цену и условия договора</label>
        <button disabled={busy || !party || !accepted} onClick={() => void send()}>Создать договор</button>
      </>}
    </>}
    {busy && <p role="status">Проверяем результат операции…</p>}{error && <p role="alert" className="feedback error">{error}</p>}
  </section>;
}
export function ContractCheckout({product, point, onLock}: {product: ProductDetail; point?: PickupPoint; onLock: (v: boolean) => void}) {
  return <ContractAccess>{account => !point ? <p>Выберите пункт выдачи для оформления договора.</p>
    : !product.tariff ? <p>Оформление недоступно: нет действующего тарифа.</p>
    : <Checkout key={`${account}:${product.id}:${point.id}`} product={product} point={point} account={account} onLock={onLock}/>}</ContractAccess>;
}
