import {useState, type FormEvent} from 'react';
import {Link} from 'react-router-dom';
import {useLoad} from '../../shared/useLoad';
import {displayTime, employeeError, getInspections, issueItem, inspect, statusName} from './api';
import type {ProblemType, Rental} from './api';

export function ReservationIssue({reservationId}: {reservationId: string}) {
  const {data: history, loading, error, setError, refresh} =
    useLoad(() => getInspections(reservationId), employeeError);
  const [busy, setBusy] = useState(false);
  const [rental, setRental] = useState<Rental>();
  const [result, setResult] = useState('healthy');
  const [invalid, setInvalid] = useState(false);
  const [decision, setDecision] = useState<'replace' | 'cancel' | 'decline'>('replace');

  const assignmentId = history?.expected_assignment_id;
  const currentInspection = history?.inspections.find(row => row.product_item_id === history.assigned_product_item_id);
  const healthy = currentInspection?.condition_ok && currentInspection.completeness_ok && currentInspection.problems.length === 0;
  const canAct = history?.reservation_status === 'active' && assignmentId != null && !error && !loading && !busy;

  async function perform(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canAct || assignmentId == null) return;
    const form = new FormData(event.currentTarget);
    setInvalid(false);
    setBusy(true);
    try {
      if (healthy) {
        setRental(await issueItem(reservationId, assignmentId));
      } else {
        const defect = result === 'problem' ? {
          type: form.get('type') as ProblemType, description: String(form.get('description')).trim(),
          reason: String(form.get('reason')).trim(), decision,
        } : undefined;
        if (defect && (!defect.description || !defect.reason)) {
          setInvalid(true);
          return;
        }
        await inspect(reservationId, assignmentId, String(form.get('comment')), defect);
      }
      await load();
    } catch (cause) {
      setError(employeeError(cause) + ' Перед продолжением обновите данные и проверьте историю.');
    } finally {
      setBusy(false);
    }
  }

  function load() {
    setInvalid(false);
    setResult('healthy');
    setDecision('replace');
    return refresh();
  }

  return <>
    <Link to="/employee/reservations">← Бронирования пункта выдачи</Link>
    <div className="employee-title"><h1>Осмотр и выдача</h1>
      <button disabled={busy || loading} onClick={() => void load()}>Обновить данные</button></div>
    <p className="reservation-number">Бронь {reservationId}</p>
    {rental && <div className="employee-success"><h2>Аренда началась</h2><p>Начало — {displayTime(rental.started_at)}</p>
      <Link to="/employee/reservations">Перейти к обновлённому списку</Link></div>}
    {error && <p className="feedback error" role="alert">{error}</p>}
    {loading ? <p role="status">Загрузка осмотров…</p> : history && <>
      <dl className="employee-summary"><div><dt>Статус брони</dt><dd>{statusName(history.reservation_status)}</dd></div>
        <div><dt>Текущий экземпляр</dt><dd>{history.assigned_product_item_id == null ? 'Назначение закрыто' : `№${history.assigned_product_item_id}`}</dd></div>
        <div><dt>Срок брони</dt><dd>{displayTime(history.expires_at)}</dd></div></dl>
      {history.reservation_status === 'cancelled' && <p role="status">Бронь отменена. Дальнейшие операции закрыты.</p>}
      {history.reservation_status === 'fulfilled' && !rental && <p role="status">Выдача уже оформлена.</p>}
      {history.reservation_status === 'expired' && <p role="status">Срок бронирования истёк.</p>}
      {history.reservation_status === 'active' && <section className="employee-panel">
        <h2>Проверка текущего экземпляра</h2>
        <form onSubmit={perform}>
          {currentInspection ? <p>{healthy ? 'Положительный осмотр текущего экземпляра сохранён.' : 'Осмотр уже сохранён. Проверьте историю.'}</p>
            : <fieldset disabled={!canAct}>
              <label>Комментарий к осмотру<textarea name="comment"/></label>
              <label className="employee-check"><input type="checkbox" required/>Комплектность проверена и соответствует</label>
              <label className="employee-check"><input type="radio" name="inspection-result" checked={result === 'healthy'} onChange={() => setResult('healthy')}/>Положительный осмотр</label>
              <label className="employee-check"><input type="radio" name="inspection-result" checked={result === 'problem'} onChange={() => setResult('problem')}/>Обнаружена проблема состояния</label>
              {result === 'healthy' ? <>
              <label className="employee-check"><input type="checkbox" required/>Состояние проверено, проблем нет</label>
              <button type="submit">Сохранить положительный осмотр</button>
              </> : <div className="employee-replacement">
                <h3>Обнаружена проблема состояния</h3>
                <label>Тип проблемы<select name="type">
                  <option value="damage">Повреждение</option><option value="malfunction">Неисправность</option><option value="other">Другая проблема состояния</option>
                </select></label>
                <label>Описание проблемы<textarea required name="description"/></label>
                <label>Причина замены (до 30 символов)<input required maxLength={30} name="reason"/></label>
                {invalid && <p role="alert">Заполните описание проблемы и причину.</p>}
                <label>Решение клиента
                  <select value={decision} onChange={event => setDecision(event.target.value as typeof decision)}>
                    <option value="replace">Заменить в этом ПВ, сохранить бронь при отсутствии замены</option>
                    <option value="cancel">Заменить или отменить бронь, если замены нет</option>
                    <option value="decline">Клиент отказался от замены, отменить бронь</option>
                  </select>
                </label>
                <button type="submit">{decision === 'decline' ? 'Подтвердить отказ и отменить бронь'
                  : 'Зафиксировать проблему и заменить'}</button>
              </div>}
            </fieldset>}
          {healthy && <fieldset disabled={!canAct} className="employee-handover">
            <label className="employee-check"><input type="checkbox" required/>Подтверждаю фактическую передачу товара клиенту</label>
            <button type="submit">Подтвердить выдачу</button>
          </fieldset>}
        </form>
      </section>}
      <section className="employee-panel"><h2>История осмотров</h2>
        {history.inspections.length === 0 ? <p>Осмотров пока нет.</p> : <ol className="employee-history">{history.inspections.map(row => <li key={row.id}>
          <strong>Экземпляр №{row.product_item_id}</strong> · {displayTime(row.inspected_at)}
          <p>{row.condition_ok ? 'Состояние исправное' : 'Есть проблема состояния'}. {row.completeness_ok ? 'Комплектность соответствует' : 'Есть недокомплектность'}.</p>
          {row.comment && <p>{row.comment}</p>}{row.problems.map((problem, index) => <p key={index}>{problem.description}</p>)}
        </li>)}</ol>}
      </section>
    </>}
    {busy && <p role="status">Сохраняем результат…</p>}
  </>;
}
