import {useEffect, useState} from 'react';
import {api} from '../../shared/api/client';
import {useLoad} from '../../shared/useLoad';
import {useReferences} from '../catalog/api';
import {DebtCard} from './DebtCard';
import {RentalCard} from './RentalCard';
import type {Rental} from './types';
import './rentals.css';

export function MyRentalsPage() {
  const {products, points} = useReferences();
  const {data, error, loading, refresh} = useLoad(
    () => api<Rental[]>('/api/rentals/'), () => 'Обновите историю перед следующей операцией.', true);
  const [paying, setPaying] = useState(false);
  const pending = data?.some(row => row.payments.some(payment => payment.status === 'pending'));
  useEffect(() => {
    if (!pending || paying) return;
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [pending, paying, refresh]);
  return <main className="rentals-page"><h1>Мои аренды</h1>
    <button disabled={loading || paying} onClick={refresh}>Обновить аренды и долги</button>
    {error && <p role="alert">{error}</p>}
    {loading && <p>Загрузка истории…</p>}
    {data?.length === 0 && <p>У вас пока нет аренд.</p>}
    {['active', 'completed'].map(status => <section className="rental-history" key={status}>
      <h2>{status === 'active' ? 'Активные аренды' : 'История аренд'}</h2>
      {data?.filter(row => row.status === status).map(row => <div key={row.id}>
        <RentalCard rental={row} product={products.get(row.product_id)} point={points.get(row.pickup_point_id)}/>
        {row.debt && <DebtCard debt={row.debt} refresh={refresh}
          disabled={loading || paying || !!error} onPaying={setPaying}/>}
      </div>)}
    </section>)}
  </main>;
}
