import {useState} from 'react';
import {Link} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {CustomerAccess} from '../auth/CustomerAccess';
import {formatDecimal} from '../product/format';
import type {PickupPoint, ProductDetail} from '../catalog/api';
import {createReservation, formatReservationDate, reservationError} from './api';
import {ReservationCountdown} from './ReservationCountdown';
import type {Reservation} from './types';
import {statusLabels} from './types';
import './reservations.css';

type Props = {product: ProductDetail; point?: PickupPoint; onCreated: () => void; onLock: (value: boolean) => void};
const requests = new Map<string, string>();
export const clearReservationOperations = () => requests.clear();

function CreationForm({product, point, onCreated, onLock}: Props) {
  const key = [useAuth().user!.id, product.id, point?.id].join('/');
  const [result, setResult] = useState<Reservation>();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit() {
    if (!point || busy) return;
    const id = requests.get(key) ?? crypto.randomUUID();
    requests.set(key, id);
    setBusy(true);
    onLock(true);
    try {
      const row = await createReservation({product_id: product.id, pickup_point_id: point.id, request_id: id});
      requests.delete(key);
      setResult(row);
      onCreated();
      window.dispatchEvent(new Event('notifications-updated'));
    } catch (cause) {
      if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) requests.delete(key);
      setError(reservationError(cause));
    } finally {
      setBusy(false);
      onLock(false);
    }
  }

  if (result) return <div className="reservation-result">
    <h3>{result.status === 'active' ? 'Товар забронирован' : statusLabels[result.status]}</h3>
    <time dateTime={result.expires_at}>{formatReservationDate(result.expires_at)}</time>
    {result.status === 'active' && <ReservationCountdown end={result.expires_at}/>}
    <Link to="/my-reservations">Мои бронирования</Link>
  </div>;
  if (!confirm || !point || !product.tariff) return <button disabled={!point || !product.tariff}
    onClick={() => setConfirm(true)}>Забронировать</button>;
  return <div className="reservation-confirmation">
    <h3>{product.name} · {point.name}</h3>
    <p>{point.address} · {formatDecimal(product.tariff.hourly_rate, false)} ₽/час</p>
    <p>60 минут — срок получения товара, а не продолжительность аренды.</p>
    {error && <p role="alert">{error} <Link to="/payment-methods">Способы оплаты</Link> · <Link to="/my-rentals">Долги</Link></p>}
    <button disabled={busy} onClick={submit}>Подтвердить бронирование</button>
    <button disabled={busy} className="secondary-button" onClick={() => setConfirm(false)}>Назад</button>
  </div>;
}

export function CreateReservation(props: Props) {
  const account = useAuth().user?.id;
  return <section className="reservation-create"><h2>Бронирование</h2>
    <CustomerAccess><CreationForm key={account + '/' + props.point?.id} {...props}/></CustomerAccess>
  </section>;
}
