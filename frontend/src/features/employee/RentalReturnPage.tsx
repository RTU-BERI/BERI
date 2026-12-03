import {useCallback, useEffect, useRef, useState} from 'react';
import {Link, Route, Routes, useParams} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {formatDecimal} from '../product/format';
import {displayTime} from './api';
import {getActiveRentals, getRentalForReturn, returnError, submitReturn} from './returnApi';
import type {RentalForReturn, RentalSummary, ReturnInput, ReturnResult} from './returnApi';
import {ReturnInspectionForm} from './ReturnInspectionForm';
import './return.css';
import {ContractNotice} from './ContractNotice';

function RentalList() {
  const [rentals, setRentals] = useState<RentalSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [search, setSearch] = useState('');
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    getActiveRentals().then(data => {
      if (active) setRentals(data);
    }).catch(failure => {
      if (active) setError(returnError(failure));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => {active = false;};
  }, [revision]);
  const query = search.trim().toLocaleLowerCase('ru-RU');
  const visible = rentals.filter(rental => `${rental.id} ${rental.product_name}`.toLocaleLowerCase('ru-RU').includes(query));

  return <>
    <div className="employee-title"><h1>Возврат товаров</h1><button disabled={loading} onClick={() => setRevision(value => value + 1)}>Обновить аренды</button></div>
    <label className="return-search">Найти по номеру аренды или названию<input type="search" value={search} onChange={event => setSearch(event.target.value)}/></label>
    {loading ? <p role="status">Загрузка аренд…</p> : error ? <p className="feedback error" role="alert">{error}</p>
      : visible.length === 0 ? <p role="status">{rentals.length === 0 ? 'Активных аренд в вашем пункте выдачи нет.' : 'Аренды не найдены.'}</p>
      : <table className="employee-table"><caption>Активные аренды вашего пункта выдачи</caption>
        <thead><tr><th>Аренда</th><th>Товар</th><th>Начало</th><th>Действие</th></tr></thead>
        <tbody>{visible.map(rental => <tr key={rental.id}>
          <td className="reservation-number">{rental.id}</td><td>{rental.product_name}<br/>Экземпляр №{rental.product_item_id}</td>
          <td>{displayTime(rental.started_at)}<ContractNotice value={rental}/></td><td><Link to={`/employee/rentals/${rental.id}`}>Оформить возврат</Link></td>
        </tr>)}</tbody></table>}
  </>;
}

function SavedReturn({result}: {result: ReturnResult}) {
  return <section className="employee-success" aria-label="Результат возврата">
    <h2>Возврат оформлен</h2>
    <p>Аренда завершена — {displayTime(result.ended_at)}</p>
    <p className="return-amount">Итоговая сумма: {formatDecimal(result.final_amount, false)} ₽</p>
    <p>Состояние вещи после возврата: {result.item_status === 'available' ? 'Доступна для аренды' : 'Недоступна для аренды'}</p>
    <p>Осмотр сохранён. Изменение сохранённого осмотра сервером не предусмотрено.</p>
    <Link to="/employee/rentals">Вернуться к активным арендам</Link>
  </section>;
}

function RentalReturn({rentalId}: {rentalId: string}) {
  const [rental, setRental] = useState<RentalForReturn | null>(null);
  const [result, setResult] = useState<ReturnResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [error, setError] = useState('');
  const requestVersion = useRef(0);
  const mounted = useRef(false);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoading(true);
    setError('');
    try {
      const data = await getRentalForReturn(rentalId);
      if (version !== requestVersion.current || !mounted.current) return;
      setRental(data);
      setResult(data.return_result);
      setNeedsRefresh(false);
    } catch (failure) {
      if (version === requestVersion.current && mounted.current) {
        setError(returnError(failure));
        setNeedsRefresh(true);
      }
    } finally {
      if (version === requestVersion.current && mounted.current) setLoading(false);
    }
  }, [rentalId]);

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => {mounted.current = false; ++requestVersion.current;};
  }, [load]);

  async function confirm(input: ReturnInput) {
    if (inFlight.current || needsRefresh || loading || !rental || rental.status !== 'active' || result) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const saved = await submitReturn(rentalId, input);
      if (saved.product_item_id !== rental.product_item_id) throw new ApiError('invalid_return_response', 'Экземпляр в ответе изменился.');
      if (mounted.current) setResult(saved);
    } catch (failure) {
      if (!mounted.current) return;
      const uncertain = !(failure instanceof ApiError) || failure.status === 0 || failure.status >= 500;
      setNeedsRefresh(true);
      setError(`${returnError(failure)}${uncertain ? ' Результат возврата пока неизвестен.' : ''} Нажмите «Обновить данные», чтобы проверить состояние аренды перед новой попыткой.`);
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  return <>
    <Link to="/employee/rentals">← Активные аренды пункта выдачи</Link>
    <div className="employee-title"><h1>Возврат и осмотр</h1><button disabled={loading || busy} onClick={() => void load()}>Обновить данные</button></div>
    <p className="reservation-number">Аренда {rentalId}</p>
    {error && <p role="alert" className="feedback error">{error}</p>}
    {loading ? <p role="status">Загрузка аренды…</p> : result ? <SavedReturn result={result}/>
      : rental && <>
        <dl className="employee-summary"><div><dt>Товар</dt><dd>{rental.product_name}</dd></div>
          <div><dt>Экземпляр</dt><dd>№{rental.product_item_id}</dd></div>
          <div><dt>Пункт выдачи</dt><dd>№{rental.pickup_point_id}</dd></div></dl>
        <ContractNotice value={rental}/>
        <ReturnInspectionForm rental={rental} disabled={busy || needsRefresh} onConfirm={input => void confirm(input)}/>
      </>}
    {busy && <p role="status">Сохраняем возврат…</p>}
  </>;
}

function RentalRoute() {
  const {rentalId = ''} = useParams();
  return <RentalReturn key={rentalId} rentalId={rentalId}/>;
}

export function RentalReturnPage() {
  return <Routes><Route index element={<RentalList/>}/><Route path=":rentalId" element={<RentalRoute/>}/></Routes>;
}
