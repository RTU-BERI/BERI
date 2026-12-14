import {useEffect, useRef} from 'react';
import {Link} from 'react-router-dom';
import {useLoad} from '../../shared/useLoad';
import {useReferences} from '../catalog/api';
import {getReservations, reservationError} from './api';
import {ReservationCard} from './ReservationCard';
import './reservations.css';

export function MyReservationsPage() {
  const {data, error, loading: refreshing, refresh} = useLoad(getReservations, reservationError);
  const {products, points, detailsError} = useReferences();
  const dueChecked = useRef(new Set<string>());
  useEffect(() => {
    const onFocus = () => {if (document.visibilityState !== 'hidden') void refresh();};
    window.addEventListener('focus', onFocus);
    document.addEventListener('visibilitychange', onFocus);
    return () => {
      window.removeEventListener('focus', onFocus);
      document.removeEventListener('visibilitychange', onFocus);
    };
  }, [refresh]);
  return <main className="reservations-page"><div className="reservations-heading"><p className="eyebrow">ВАШИ ВЕЩИ НА ВРЕМЯ</p><h1>Мои бронирования</h1></div>
  <div className="reservations-list" aria-busy={refreshing}>
    {!data && refreshing && <div className="catalog-state" role="status">Загрузка бронирований…</div>}
    {error && <div className="feedback error" role="alert">{error}<button type="button" disabled={refreshing} onClick={() => void refresh()}>Повторить загрузку бронирований</button></div>}
    {detailsError && data && <p className="feedback">Часть сведений о товарах или пунктах выдачи недоступна. Бронирования показаны по данным сервера.</p>}
    {data && data.reservations.length === 0 && <div className="catalog-state"><h2>У вас пока нет бронирований</h2><p><Link to="/catalog">Перейти в каталог</Link></p></div>}
    {data && data.reservations.map(reservation => <ReservationCard key={reservation.id} reservation={reservation}
      product={products.get(reservation.product_id)} point={points.get(reservation.pickup_point_id)} clock={data.clock} refresh={refresh}
      onElapsed={() => {const key = reservation.id + reservation.expires_at; if (!dueChecked.current.has(key)) {
        dueChecked.current.add(key); void refresh();
      }}}/>)}
    {data && <button type="button" className="secondary-button" disabled={refreshing} onClick={() => void refresh()}>{refreshing ? 'Обновляем…' : 'Обновить бронирования'}</button>}
  </div></main>;
}
