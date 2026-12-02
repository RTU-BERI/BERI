import {useCallback, useEffect, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {ApiError} from '../../shared/api/client';
import {useAuth} from '../auth/AuthProvider';
import {debtError, getDebts} from './api';
import {DebtCard} from './DebtCard';
import type {Debt} from './types';
import {RentalsList} from './RentalsList';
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

function CustomerRentals() {
  const [revision, setRevision] = useState(0);
  const onVerified = useCallback(() => setRevision(value => value + 1), []);
  return <><RentalsList revision={revision}/><DebtsList onVerified={onVerified}/></>;
}

export function MyRentalsPage() {
  const auth = useAuth();
  const location = useLocation();
  return <main className="rentals-page"><div className="rentals-heading">
    <p className="eyebrow">ВАШИ ВЕЩИ НА ВРЕМЯ</p><h1>Мои аренды</h1><p>Аренды, тестовая оплата и задолженность.</p>
  </div>
    {auth.status === 'loading' || auth.loadError ? <div className="feedback" role="status">{auth.loadError ?? 'Проверяем сессию…'}
      {auth.loadError && <button type="button" onClick={() => void auth.refresh()}>Повторить проверку</button>}</div>
      : !auth.authenticated ? <p className="feedback">{auth.notice ?? 'Для просмотра своих аренд и долгов войдите в аккаунт.'}{' '}
        <Link to="/login" state={{returnTo: location.pathname}}>Войти в аккаунт</Link></p>
      : auth.user?.account_type !== 'customer' ? <p className="feedback" role="alert">Раздел доступен только клиентам.</p>
      : <CustomerRentals key={auth.user.id}/>}
  </main>;
}
