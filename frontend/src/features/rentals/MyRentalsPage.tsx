import {Link} from 'react-router-dom';
import {useCallback, useEffect, useRef, useState} from 'react';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {CustomerAccess} from '../auth/CustomerAccess';
import {debtError, getDebts} from './api';
import {DebtCard} from './DebtCard';
import type {Debt} from './types';
import {getProducts} from '../catalog/api';
import type {Product} from '../catalog/types';
import {getPickupPoints} from '../product/api';
import type {PickupPoint} from '../product/types';
import {getRentals} from './api';
import {RentalCard} from './RentalCard';
import './rentals.css';

function DebtsList({onVerified}: {onVerified: () => void}) {
  const auth = useAuth();
  const [data, setData] = useState<Debt[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(true);
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(new Set<string>());
  const initialRequest = useRef<ReturnType<typeof getDebts> | null>(null);
  const onBusy = useCallback((id: string, value: boolean) => setBusy(previous => {
    if (previous.has(id) === value) return previous;
    const next = new Set(previous); if (value) next.add(id); else next.delete(id); return next;
  }), []);
  useEffect(() => {
    let active = true;
    setRefreshing(true); setError(null);
    // Share the initial read across StrictMode effect setup/cleanup.
    const request = retry === 0 ? (initialRequest.current ??= getDebts()) : getDebts();
    void request.then(next => {if (active) setData(next);}).catch(e => {
      if (!active) return;
      setError(debtError(e));
      if (e instanceof ApiError && [401, 403].includes(e.status)) {setData(null); void auth.refresh();}
    }).finally(() => {if (active) setRefreshing(false);});
    return () => {active = false;};
  }, [retry, auth.refresh]);
  return <section className="rental-debts" aria-labelledby="rental-debts-title">
    <h2 id="rental-debts-title">Тестовая оплата и долги</h2>
    <p>Здесь показаны только ваши долги и последний известный результат оплаты по ним.</p>
    {refreshing && <p className="feedback" role="status">Загрузка долгов…</p>}
    {error && <p role="alert" className="feedback error">{error}</p>}
    {data && error && <p className="rental-muted">Показаны ранее полученные данные. Обновите список перед погашением.</p>}
    {data?.length === 0 && !error && !refreshing && <div className="catalog-state">Долгов нет. Сведения об арендах и оплатах без долга здесь не представлены.</div>}
    {data?.map(debt => <DebtCard key={debt.id} initial={debt} listRefreshing={refreshing || error !== null} onBusy={onBusy} onVerified={onVerified}/>)}
    <button type="button" className="secondary-button" disabled={refreshing || busy.size > 0}
      onClick={() => setRetry(value => value + 1)}>Обновить список долгов</button>
  </section>;
}

function RentalsList({revision}: {revision: number}) {
  const auth = useAuth();
  const [data, setData] = useState<Awaited<ReturnType<typeof getRentals>> | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [points, setPoints] = useState<PickupPoint[]>([]);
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
    });
    return () => {active = false;};
  }, [retry, revision, auth.refresh]);
  const groups = [{status: 'active', title: 'Активные аренды'}, {status: 'completed', title: 'История аренд'}] as const;
  return <section className="rental-history" aria-label="Ваши аренды">
    {loading && <p className="feedback" role="status">Загрузка аренд…</p>}
    {error && <p className="feedback error" role="alert">{error}</p>}
    {data && error && <p className="rental-muted">Показаны ранее полученные сведения. Обновите их для проверки состояния.</p>}
    {data?.rentals.length === 0 && <div className="catalog-state"><h2>У вас пока нет аренд</h2><p>Аренда начинается после выдачи товара.</p><Link to="/my-reservations">Мои бронирования</Link></div>}
    {data && data.rentals.length > 0 && groups.map(group => {
      const rows = data.rentals.filter(rental => rental.status === group.status);
      return <section key={group.status} aria-label={group.title}>
        <h2>{group.title}</h2>
        {rows.length === 0 && <p>Нет аренд в этом разделе.</p>}
        {rows.map(rental => <RentalCard key={rental.id} rental={rental} clock={data.clock}
          product={products.find(product => product.id === rental.product_id)}
          point={points.find(point => point.id === rental.pickup_point_id)}/>)}
      </section>;
    })}
    <button type="button" className="secondary-button" disabled={loading} onClick={() => setRetry(value => value + 1)}>Обновить аренды</button>
  </section>;
}

function CustomerRentals() {
  const [revision, setRevision] = useState(0);
  const onVerified = useCallback(() => setRevision(value => value + 1), []);
  return <><RentalsList revision={revision}/><DebtsList onVerified={onVerified}/></>;
}

export function MyRentalsPage() {
  const auth = useAuth();
  return <main className="rentals-page"><div className="rentals-heading">
    <p className="eyebrow">ВАШИ ВЕЩИ НА ВРЕМЯ</p><h1>Мои аренды</h1><p>Аренды, тестовая оплата и задолженность.</p>
  </div>
    <CustomerAccess><CustomerRentals key={auth.user?.id}/></CustomerAccess>
  </main>;
}
