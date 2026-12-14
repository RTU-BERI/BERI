import {useEffect, useState} from 'react';
import {Link} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {ProductImage} from '../product/ProductImage';
import {formatDecimal} from '../product/format';
import type {PickupPoint, ProductDetail} from '../catalog/api';
import {formatReservationDate, getReservations, reservationError} from './api';
import {beginOperation, forgetOperation, getOperation, sendOperation} from './operations';
import {CustomerAccess} from '../auth/CustomerAccess';
import {ReservationCountdown} from './ReservationCountdown';
import {statusLabels} from './types';
import type {ReservationResult} from './types';
import './reservations.css';

type Props = {product: ProductDetail; point?: PickupPoint; onCreated: () => void; onLock: (locked: boolean) => void};

function CreationForm({product, point, onCreated, onLock, accountId}: Props & {accountId: string}) {
  const [operation, setOperation] = useState(() => getOperation(accountId));
  const [result, setResult] = useState<ReservationResult | undefined>(operation?.result);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{message: string; openDebt: boolean} | null>(null);
  const [checkError, setCheckError] = useState('');
  useEffect(() => {onLock(busy); return () => onLock(false);}, [busy, onLock]);

  async function refreshResult() {
    if (!result || !operation) return;
    try {
      const {reservations, clock} = await getReservations();
      const reservation = reservations.find(row => row.id === result.reservation.id);
      if (!reservation) throw new Error();
      if (getOperation(accountId) !== operation) return;
      operation.result = {reservation, clock};
      setResult(operation.result);
      setCheckError('');
    } catch {
      setCheckError('Не удалось проверить статус. Откройте «Мои бронирования».');
    }
  }

  async function submit() {
    if (busy || !point || !product.tariff) return;
    const op = beginOperation(accountId, product.id, point.id);
    if (op.input.product_id !== product.id || op.input.pickup_point_id !== point.id) return;
    setBusy(true);
    setError(null);
    setOperation(op);
    try {
      setResult(await sendOperation(op));
      setConfirming(false);
      onCreated();
    } catch (e) {
      setError({message: reservationError(e), openDebt: e instanceof ApiError && e.code === 'open_debt'});
      // Неизвестный результат оставляет тот же UUID для повтора.
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && getOperation(accountId) === op) {
        forgetOperation(accountId);
        setOperation(undefined);
      }
    } finally {
      setBusy(false);
    }
  }

  const sameTarget = !operation || operation.input.product_id === product.id && operation.input.pickup_point_id === point?.id;
  if (!sameTarget) return <div className="feedback" role="status">
    <p>{operation?.result ? 'Результат предыдущего бронирования доступен в вашем списке.' : 'Результат предыдущей операции ещё не подтверждён. Сначала проверьте её, чтобы не создать вторую бронь.'}</p>
    <p><Link to={`/products/${operation!.input.product_id}?pickup_point=${operation!.input.pickup_point_id}`}>Вернуться к предыдущей операции</Link> · <Link to="/my-reservations">Мои бронирования</Link></p>
    {operation?.result && <button type="button" onClick={() => {forgetOperation(accountId); setOperation(undefined); setResult(undefined);}}>Начать новую операцию</button>}
  </div>;
  if (result) return <div className="reservation-result">
    <h3>{result.reservation.status === 'active' ? 'Товар забронирован' : `Бронирование: ${statusLabels[result.reservation.status]}`}</h3>
    <p>{product.name} · {point?.name}</p><p>{point?.address}</p>
    <p className="reservation-id">Бронирование № {result.reservation.id}</p>
    <p>Срок действия: <time dateTime={result.reservation.expires_at}>{formatReservationDate(result.reservation.expires_at)}</time></p>
    <ReservationCountdown reservation={result.reservation} clock={result.clock} onElapsed={() => void refreshResult()}/>
    {checkError && <p className="feedback error" role="alert">{checkError}</p>}
    <button type="button" className="secondary-button" onClick={() => void refreshResult()}>Проверить статус</button>
    <p><Link to="/my-reservations">Мои бронирования</Link></p>
    <button type="button" className="secondary-button" onClick={() => {forgetOperation(accountId); setOperation(undefined); setResult(undefined); setConfirming(true);}}>Создать ещё одно бронирование</button>
  </div>;
  return <>
    {!point && <p className="reservation-muted">Выберите пункт выдачи для бронирования.</p>}
    {!product.tariff && <p className="reservation-muted">Бронирование недоступно: действующий тариф не указан.</p>}
    {error && <div className="feedback error" role="alert">
      {error.message}
      {error.openDebt && <> <Link to="/my-rentals">Мои аренды</Link></>}
    </div>}
    {operation && !result && <p className="feedback">Результат операции пока неизвестен. Повтор использует тот же идентификатор и не создаст дубликат.</p>}
    {confirming || operation ? <div className="reservation-confirmation">
      <h3>Подтвердите бронирование</h3>
      <div className="reservation-product-preview"><ProductImage image={product.image_url} name={product.name}/><div>
        <p>{product.name}</p><p>{point?.name}</p><p>{point?.address}</p>
        {product.tariff && <p>{formatDecimal(product.tariff.hourly_rate, false)} ₽/час</p>}
      </div></div>
      <p className="reservation-muted">Бронь удерживает экземпляр на 60 минут с момента создания на сервере. Это срок получения товара, а не продолжительность аренды.</p>
      <div className="reservation-actions"><button type="button" disabled={busy || !point || !product.tariff} onClick={() => void submit()}>
        {busy ? 'Бронируем…' : operation ? 'Повторить эту операцию' : 'Подтвердить бронирование'}</button>
        {!operation && <button type="button" className="secondary-button" disabled={busy} onClick={() => setConfirming(false)}>Вернуться к товару</button>}
      </div>
    </div> : <button type="button" disabled={!point || !product.tariff} onClick={() => {setConfirming(true); setError(null);}}>Забронировать</button>}
  </>;
}

export function CreateReservation(props: Props) {
  const auth = useAuth();
  return <section className="reservation-create" aria-labelledby="reservation-create-title"><h2 id="reservation-create-title">Бронирование</h2>
    <CustomerAccess><CreationForm key={auth.user?.id} {...props} accountId={auth.user?.id ?? ''}/></CustomerAccess>
  </section>;
}
