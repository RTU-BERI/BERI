import {useEffect, useRef, useState} from 'react';
import {Link} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {getProducts} from '../catalog/api';
import type {Product} from '../catalog/types';
import {getPickupPoints} from '../product/api';
import type {PickupPoint} from '../product/types';
import {getRentals} from './api';
import {RentalCard} from './RentalCard';

export function RentalsList({revision}: {revision: number}) {
  const auth = useAuth();
  const [data, setData] = useState<Awaited<ReturnType<typeof getRentals>> | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [points, setPoints] = useState<PickupPoint[]>([]);
  const [referencesError, setReferencesError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  const initial = useRef<ReturnType<typeof getRentals> | null>(null);
  const references = useRef<Promise<[PromiseSettledResult<Product[]>, PromiseSettledResult<PickupPoint[]>]> | null>(null);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(null);
    const request = retry === 0 && revision === 0 ? (initial.current ??= getRentals()) : getRentals();
    void request.then(next => {if (active) setData(next);}).catch(e => {
      if (!active) return;
      setError(e instanceof ApiError && e.status === 403 ? 'Доступ к арендам не подтверждён.' : 'Не удалось загрузить аренды. Повторите проверку.');
      if (e instanceof ApiError && [401, 403].includes(e.status)) {setData(null); void auth.refresh();}
    }).finally(() => {if (active) setLoading(false);});
    references.current ??= Promise.allSettled([getProducts('', ''), getPickupPoints()]);
    void references.current.then(([catalog, pickup]) => {
      if (!active) return;
      if (catalog.status === 'fulfilled') setProducts(catalog.value);
      if (pickup.status === 'fulfilled') setPoints(pickup.value);
      setReferencesError(catalog.status === 'rejected' || pickup.status === 'rejected');
    });
    return () => {active = false;};
  }, [retry, revision, auth.refresh]);
  const groups = [{status: 'active', title: 'Активные аренды'}, {status: 'completed', title: 'История аренд'}] as const;
  return <section className="rental-history" aria-label="Ваши аренды">
    {loading && <p className="feedback" role="status">Загрузка аренд…</p>}
    {error && <p className="feedback error" role="alert">{error}</p>}
    {data && error && <p className="rental-muted">Показаны ранее полученные сведения. Обновите их для проверки состояния.</p>}
    {referencesError && data && <p className="feedback">Часть сведений о товарах и пунктах выдачи недоступна. Аренды сохранены в списке.</p>}
    {data?.rentals.length === 0 && <div className="catalog-state"><h2>У вас пока нет аренд</h2><p>Аренда начинается после выдачи товара.</p><Link to="/my-reservations">Мои бронирования</Link></div>}
    {data && data.rentals.length > 0 && groups.map(group => <section key={group.status} aria-label={group.title}>
      <h2>{group.title}</h2>
      {data.rentals.filter(rental => rental.status === group.status).length === 0 ? <p className="rental-muted">{group.status === 'active' ? 'Активных аренд нет.' : 'Завершённых аренд пока нет.'}</p>
        : data.rentals.filter(rental => rental.status === group.status).map(rental => <RentalCard key={rental.id} rental={rental}
          product={products.find(product => product.id === rental.product_id)} point={points.find(point => point.id === rental.pickup_point_id)} clock={data.clock}/>)}
    </section>)}
    <button type="button" className="secondary-button" disabled={loading} onClick={() => setRetry(value => value + 1)}>Обновить аренды</button>
  </section>;
}
