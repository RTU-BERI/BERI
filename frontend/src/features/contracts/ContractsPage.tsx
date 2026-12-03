import {useCallback, useEffect, useRef, useState} from 'react';
import {Link, useParams} from 'react-router-dom';
import {ContractAccess} from './ContractAccess';
import {cancelContract, contractError, getContract, getExtensions, getPayments, labels, listContracts, money, moscowTime, payContract, uuid} from './api';
import type {Contract, Extension, Payment} from './api';
import {beginPayment, operationEpoch, paymentOperation, savePayment} from './operations';
import {documentLabels, downloadDocument, getDocuments} from './documents';
import type {Document, DocumentList} from './documents';
import './contracts.css';

function Summary({contract: c}: {contract: Contract}) {
  return <><h2><Link to={`/my-contracts/${c.id}`}>{c.number}</Link></h2><h3>{c.item_snapshot.product_name}</h3>
    <p>{c.item_snapshot.pickup_point_name} · {c.item_snapshot.pickup_point_address}</p>
    <p>Статус: <strong>{labels[c.status]}</strong>{c.is_overdue && ' · Срок истёк'}{c.pending_kind && ' · Платёж обрабатывается'}</p>
    {c.requires_attention && <p role="status" className="feedback">Требуется внимание сотрудника. {c.attention_reason}</p>}
    <dl><div><dt>Арендатор</dt><dd>{c.party_type === 'individual' ? 'Физическое лицо' : 'Юридическое лицо'}</dd></div>
      <div><dt>Первоначальный срок</dt><dd>{c.original_duration_days} дн.</dd></div>
      <div><dt>Начало договора</dt><dd>{moscowTime(c.planned_start_at)}</dd></div><div><dt>Первоначальное окончание</dt><dd>{moscowTime(c.planned_end_at)}</dd></div>
      <div><dt>Текущее окончание</dt><dd>{moscowTime(c.current_end_at)}</dd></div><div><dt>Почасовой тариф</dt><dd>{money(c.hourly_rate_applied)}/час</dd></div>
      <div><dt>Первоначальная сумма</dt><dd>{money(c.initial_amount)}</dd></div><div><dt>Всего оплачено</dt><dd>{money(c.total_paid_amount)}</dd></div></dl>
  </>;
}
function List() {
  const [rows, setRows] = useState<Contract[] | null>(null); const [error, setError] = useState(''); const [revision, setRevision] = useState(0);
  useEffect(() => {let active = true; setRows(null); setError(''); listContracts().then(v => {if (active) setRows(v);}).catch(e => {if (active) setError(contractError(e));}); return () => {active = false;};}, [revision]);
  return <><h1>Мои договоры</h1><button onClick={() => setRevision(v => v + 1)}>Обновить договоры</button>
    {error ? <p role="alert" className="feedback error">{error}</p> : rows === null ? <p role="status">Загрузка договоров…</p> : rows.length === 0 ? <p>Договоров пока нет. <Link to="/catalog">Выбрать товар</Link></p>
      : rows.map(c => <article key={c.id} className="contract-card"><Summary contract={c}/></article>)}
    <p>История прежних операций: <Link to="/my-reservations">бронирования</Link> · <Link to="/my-rentals">аренды</Link>.</p>
  </>;
}
function Documents({contractId, revision}: {contractId: string; revision: number}) {
  const [data, setData] = useState<DocumentList | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const alive = useRef(true); const inFlight = useRef(false);
  useEffect(() => {alive.current = true; return () => {alive.current = false;};}, []);
  useEffect(() => {let active = true; setError(''); setData(null); getDocuments(contractId).then(v => {if (active) setData(v);}).catch(e => {if (active) setError(contractError(e));}); return () => {active = false;};}, [contractId, revision]);
  async function download(doc: Document) {
    if (inFlight.current) return; inFlight.current = true; setBusy(true); setError(''); const epoch = operationEpoch();
    try {await downloadDocument(doc, () => alive.current && operationEpoch() === epoch);}
    catch (e) {if (alive.current) setError(contractError(e));}
    finally {inFlight.current = false; if (alive.current) setBusy(false);}
  }
  return <section className="contract-panel"><h2>Документы PDF</h2><p>Учебные документы и квитанции. Квитанция не является фискальным чеком.</p>
    {error && <p role="alert" className="feedback error">{error}</p>}{!data && !error && <p role="status">Загрузка документов…</p>}
    {data && <>{data.documents.length === 0 && <p>Готовых документов пока нет.</p>}<ul>{data.documents.map(doc => <li key={doc.id}>{documentLabels[doc.type]} · {doc.number} · {moscowTime(doc.created_at)}{' '}<button disabled={busy} onClick={() => void download(doc)}>Скачать {documentLabels[doc.type]}</button></li>)}</ul>
      {data.pending_types.length > 0 && <p role="status">Документы готовятся: {data.pending_types.map(t => documentLabels[t]).join(', ')}. Обновите данные позже.</p>}</>}
  </section>;
}
function Detail({ident, account}: {ident: string; account: string}) {
  const [data, setData] = useState<{contract: Contract; payments: Payment[]; extensions: Extension[]} | null>(null);
  const [error, setError] = useState(''); const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(''); const [revision, setRevision] = useState(0); const [cancelConfirm, setCancelConfirm] = useState(false);
  const [stored, setStored] = useState(() => paymentOperation(account, ident)); const alive = useRef(true); const flight = useRef(false); const generation = useRef(0);
  const load = useCallback(async () => {
    const g = ++generation.current; setLoading(true); setError('');
    try {
      const [contract, payments, extensions] = await Promise.all([getContract(ident), getPayments(ident), getExtensions(ident)]);
      if (!alive.current || g !== generation.current) return;
      setData({contract, payments, extensions}); setRevision(v => v + 1);
      const previous = paymentOperation(account, ident);
      // History has no idempotency key. Only reconcile an operation already marked terminal;
      // an unknown key must be replayed to learn its own authoritative outcome.
      const observed = previous?.paymentId ? payments.find(p => p.id === previous.paymentId) : undefined;
      const reconciled = previous && observed ? {...previous, state: observed.status, updated: Date.now()} : previous;
      if (reconciled) savePayment(account, ident, reconciled, operationEpoch());
      setStored(reconciled);
    } catch (e) {if (alive.current && g === generation.current) {setData(null); setError(contractError(e));}}
    finally {if (alive.current && g === generation.current) setLoading(false);}
  }, [ident, account]);
  useEffect(() => {alive.current = true; void load(); return () => {alive.current = false; ++generation.current;};}, [load]);
  async function pay() {
    if (!data || loading || flight.current) return;
    flight.current = true; setBusy(true); setError(''); setNotice(''); const epoch = operationEpoch();
    try {
      const op = beginPayment(account, ident, data.contract.can_pay && !data.contract.pending_kind);
      setStored(op);
      const payment = await payContract(ident, op.key);
      const saved = {...op, state: payment.status, updated: Date.now(), paymentId: payment.id}; savePayment(account, ident, saved, epoch);
      if (!alive.current || operationEpoch() !== epoch) return;
      setStored(saved); setNotice(labels[payment.status]); await load();
    } catch (e) {if (alive.current && operationEpoch() === epoch) {setStored(paymentOperation(account, ident)); setError(contractError(e)); await load(); setError(contractError(e));}}
    finally {flight.current = false; if (alive.current) setBusy(false);}
  }
  async function cancel() {
    if (!data?.contract.can_cancel || !cancelConfirm || flight.current) return;
    flight.current = true; setBusy(true); const epoch = operationEpoch();
    try {await cancelContract(ident); if (alive.current && operationEpoch() === epoch) {setCancelConfirm(false); setNotice('Договор отменён.'); await load();}}
    catch (e) {if (alive.current && operationEpoch() === epoch) {await load(); setError(contractError(e));}}
    finally {flight.current = false; if (alive.current) setBusy(false);}
  }
  const unresolved = stored && ['unknown', 'pending'].includes(stored.state);
  return <><Link to="/my-contracts">← Мои договоры</Link><h1>Договор аренды</h1><button disabled={busy || loading} onClick={() => void load()}>Обновить данные договора</button>
    {loading && <p role="status">Проверяем договор и историю платежей…</p>}{error && <p role="alert" className="feedback error">{error}</p>}{notice && <p role="status" className="feedback">{notice}</p>}
    {data && <><article className="contract-card"><Summary contract={data.contract}/>
      <p>Учебная тестовая предоплата. Настоящие деньги не списываются.</p>
      {(data.contract.can_pay || unresolved) && <>
        {unresolved && <p role="status">Результат сохранённой операции требует проверки. Повтор использует прежний ключ, включая после перезагрузки. Новый платёж автоматически не создаётся.</p>}
        <button disabled={busy || loading || (!unresolved && !data.contract.can_pay)} onClick={() => void pay()}>{unresolved ? 'Проверить прежнюю оплату' : 'Оплатить договор тестовым методом'}</button>
      </>}
      {data.contract.pending_kind && <p role="status">Платёж обрабатывается. Выдача и отмена недоступны до окончательного результата.</p>}
      {data.contract.can_cancel && !unresolved && <><label className="contract-check"><input type="checkbox" checked={cancelConfirm} disabled={busy} onChange={e => setCancelConfirm(e.target.checked)}/>Подтверждаю отмену неоплаченного договора</label><button disabled={busy || loading || !cancelConfirm} onClick={() => void cancel()}>Отменить договор</button></>}
      {data.contract.can_extend && <p>Продление доступно через привязанный Telegram. <Link to="/login">Открыть настройки Telegram</Link></p>}
    </article>
      <section className="contract-panel"><h2>История платежей</h2>{data.payments.length === 0 ? <p>Платежей пока нет.</p> : <ol>{data.payments.map(p => <li key={p.id}>{p.purpose === 'initial' ? 'Первоначальная оплата' : 'Оплата продления'} · {money(p.amount)} · {labels[p.status]} · {moscowTime(p.created_at)}{p.resolved_at && <> · Результат: {moscowTime(p.resolved_at)}</>}</li>)}</ol>}</section>
      <section className="contract-panel"><h2>История продлений</h2>{data.extensions.length === 0 ? <p>Продлений пока нет.</p> : <ol>{data.extensions.map(e => <li key={e.id}>{moscowTime(e.old_end_at)} → {moscowTime(e.new_end_at)} · {e.duration_days} дн. · {money(e.amount)} · {labels[e.status] ?? e.status}<br/>Создано: {moscowTime(e.created_at)}{e.resolved_at && <> · Результат: {moscowTime(e.resolved_at)}</>}{e.applied_at && <> · Применено: {moscowTime(e.applied_at)}</>}</li>)}</ol>}</section>
      <Documents contractId={ident} revision={revision}/>
    </>}
  </>;
}
export function ContractsPage({detail = false}: {detail?: boolean}) {
  const {id = ''} = useParams();
  return <main className="contracts-page"><ContractAccess>{account => detail ? uuid(id) ? <Detail key={`${account}:${id}`} account={account} ident={id}/>
    : <><h1>Договор не найден</h1><Link to="/my-contracts">Вернуться к договорам</Link></> : <List key={account}/>}</ContractAccess></main>;
}
