import {useEffect, useState} from 'react';
import {useLoad} from '../../shared/useLoad';
import {useReferences} from '../catalog/api';
import {ProductImage} from '../product/ProductImage';
import {cancelReservation, formatReservationDate, getReservations, reservationError} from './api';
import {ReservationCountdown} from './ReservationCountdown';
import {statusLabels} from './types';
import './reservations.css';

export function MyReservationsPage() {
  const {data, error, loading, refresh} = useLoad(getReservations, reservationError, true);
  const {products, points} = useReferences();
  const [confirm, setConfirm] = useState('');
  const [message, setMessage] = useState('');
  const deadline = Math.min(...(data ?? []).filter(row => row.status === 'active')
    .map(row => Date.parse(row.expires_at)));
  useEffect(() => {
    if (!Number.isFinite(deadline)) return;
    let retry: number | undefined;
    let remaining = 6;
    function check() {
      void refresh();
      if (--remaining > 0) retry = window.setTimeout(check, 5000);
    }
    const timer = window.setTimeout(check, Math.max(0, deadline - Date.now()));
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(retry);
    };
  }, [deadline, refresh]);

  async function cancel(id: string) {
    if (confirm !== id) return setConfirm(id);
    setConfirm('');
    setMessage('');
    try {await cancelReservation(id);}
    catch (cause) {setMessage(reservationError(cause));}
    await refresh();
  }
  return <main className="reservations-page"><h1>Мои бронирования</h1>
    {(message || error) && <p role="alert">{message || error}</p>}
    {data?.length === 0 && <p>У вас пока нет бронирований</p>}
    <div className="reservations-list">{data?.map(row => {
      const product = products.get(row.product_id);
      const point = points.get(row.pickup_point_id);
      const name = product?.name ?? 'Товар № ' + row.product_id;
      return <article className="reservation-card" key={row.id}>
        <ProductImage image={product?.image_url ?? null} name={name}/>
        <div className="reservation-card__body"><h2>{name}</h2>
          <p>Бронь № {row.id}</p><p>Статус: {statusLabels[row.status]}</p>
          <p>{point?.name} · {point?.address}</p>
          {row.status === 'active' && <>
            <p>Получить до {formatReservationDate(row.expires_at)}</p>
            <ReservationCountdown end={row.expires_at}/>
            {confirm === row.id && <p>Подтвердите отмену повторным нажатием.</p>}
            <button disabled={loading || !!error} onClick={() => cancel(row.id)}>Отменить бронирование</button>
          </>}
        </div>
      </article>;
    })}</div>
    <button disabled={loading} onClick={refresh}>Обновить бронирования</button>
  </main>;
}
