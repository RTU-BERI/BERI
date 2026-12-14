import {useState} from 'react';
import {Link, Route, Routes, useParams} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {formatDecimal} from '../product/format';
import {useLoad} from '../../shared/useLoad';
import {displayTime, getActiveRentals, getRentalForReturn, employeeError, submitReturn} from './api';
import type {ReturnInput, ReturnResult} from './api';
import {ReturnInspectionForm} from './ReturnInspectionForm';
import './return.css';

function RentalList() {
  const {data: rentals = [], loading, error, refresh} = useLoad(getActiveRentals, employeeError);
  const [search, setSearch] = useState('');
  const query = search.trim().toLocaleLowerCase('ru-RU');
  const visible = rentals.filter(rental => `${rental.id} ${rental.product_name}`.toLocaleLowerCase('ru-RU').includes(query));

  return <>
    <div className="employee-title"><h1>Возврат товаров</h1><button disabled={loading} onClick={refresh}>Обновить аренды</button></div>
    <label className="return-search">Найти по номеру аренды или названию<input type="search" value={search} onChange={event => setSearch(event.target.value)}/></label>
    {loading ? <p role="status">Загрузка аренд…</p> : error ? <p className="feedback error" role="alert">{error}</p>
      : visible.length === 0 ? <p role="status">{rentals.length === 0 ? 'Активных аренд в вашем пункте выдачи нет.' : 'Аренды не найдены.'}</p>
      : <table className="employee-table"><caption>Активные аренды вашего пункта выдачи</caption>
        <thead><tr><th>Аренда</th><th>Товар</th><th>Начало</th><th>Действие</th></tr></thead>
        <tbody>{visible.map(rental => <tr key={rental.id}>
          <td className="reservation-number">{rental.id}</td><td>{rental.product_name}<br/>Экземпляр №{rental.product_item_id}</td>
          <td>{displayTime(rental.started_at)}</td><td><Link to={`/employee/rentals/${rental.id}`}>Оформить возврат</Link></td>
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
  const {data: rental, setData, loading, error, setError, refresh} =
    useLoad(() => getRentalForReturn(rentalId), employeeError);
  const [busy, setBusy] = useState(false);
  const result = rental?.return_result;

  async function confirm(input: ReturnInput) {
    if (busy || loading || error || rental?.status !== 'active') return;
    setBusy(true);
    try {
      const saved = await submitReturn(rentalId, input);
      if (saved.product_item_id !== rental.product_item_id) throw new Error();
      setData({...rental, status: 'completed', return_result: saved});
    } catch (failure) {
      const unknown = !(failure instanceof ApiError) || failure.status < 400 || failure.status >= 500;
      setError((unknown ? 'Результат возврата пока неизвестен.' : employeeError(failure))
        + ' Нажмите «Обновить данные» перед новой попыткой.');
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Link to="/employee/rentals">← Активные аренды пункта выдачи</Link>
    <div className="employee-title"><h1>Возврат и осмотр</h1><button disabled={loading || busy} onClick={refresh}>Обновить данные</button></div>
    <p className="reservation-number">Аренда {rentalId}</p>
    {error && <p role="alert" className="feedback error">{error}</p>}
    {loading ? <p role="status">Загрузка аренды…</p> : result ? <SavedReturn result={result}/>
      : rental && <>
        <dl className="employee-summary"><div><dt>Товар</dt><dd>{rental.product_name}</dd></div>
          <div><dt>Экземпляр</dt><dd>№{rental.product_item_id}</dd></div>
          <div><dt>Пункт выдачи</dt><dd>№{rental.pickup_point_id}</dd></div></dl>
        <ReturnInspectionForm rental={rental} disabled={busy || !!error} onConfirm={input => void confirm(input)}/>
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
