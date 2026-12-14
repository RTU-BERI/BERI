import {Link} from 'react-router-dom';
import {useState} from 'react';
import {useLoad} from '../../shared/useLoad';
import {useAuth} from '../auth/AuthProvider';
import {CustomerAccess} from '../auth/CustomerAccess';
import {useReferences} from '../catalog/api';
import {debtError, getDebts, getRentals} from './api';
import {DebtCard} from './DebtCard';
import {RentalCard} from './RentalCard';
import './rentals.css';

function CustomerRentals() {
  const {products, points} = useReferences();
  const {data, loading, error, refresh} = useLoad(getRentals, () => 'Не удалось загрузить аренды.');
  const debts = useLoad(getDebts, debtError);
  const [busy, setBusy] = useState(false);
  const groups = [{status: 'active', title: 'Активные аренды'}, {status: 'completed', title: 'История аренд'}] as const;
  return <><section className="rental-history" aria-label="Ваши аренды">
    {loading && <p className="feedback" role="status">Загрузка аренд…</p>}
    {error && <p className="feedback error" role="alert">{error}</p>}
    {data?.rentals.length === 0 && <div className="catalog-state"><h2>У вас пока нет аренд</h2><p>Аренда начинается после выдачи товара.</p><Link to="/my-reservations">Мои бронирования</Link></div>}
    {data && data.rentals.length > 0 && groups.map(group => {
      const rows = data.rentals.filter(rental => rental.status === group.status);
      return <section key={group.status} aria-label={group.title}>
        <h2>{group.title}</h2>
        {rows.length === 0 && <p>Нет аренд в этом разделе.</p>}
        {rows.map(rental => <RentalCard key={rental.id} rental={rental} clock={data.clock}
          product={products.get(rental.product_id)}
          point={points.get(rental.pickup_point_id)}/>)}
      </section>;
    })}
    <button type="button" className="secondary-button" disabled={loading} onClick={refresh}>Обновить аренды</button>
  </section>

  <section className="rental-debts" aria-labelledby="rental-debts-title">
    <h2 id="rental-debts-title">Тестовая оплата и долги</h2>
    {debts.loading && <p role="status">Загрузка долгов…</p>}
    {debts.error && <p role="alert" className="feedback error">{debts.error}</p>}
    {debts.data?.length === 0 && <p>Долгов нет.</p>}
    {debts.data?.map(debt => <DebtCard key={debt.id} initial={debt}
      listRefreshing={debts.loading || busy} onBusy={setBusy} onVerified={refresh}/>)}
    <button className="secondary-button" disabled={debts.loading || busy}
      onClick={debts.refresh}>Обновить список долгов</button>
  </section></>;
}

export function MyRentalsPage() {
  const auth = useAuth();
  return <main className="rentals-page"><div className="rentals-heading">
    <p className="eyebrow">ВАШИ ВЕЩИ НА ВРЕМЯ</p><h1>Мои аренды</h1><p>Аренды, тестовая оплата и задолженность.</p>
  </div>
    <CustomerAccess><CustomerRentals key={auth.user?.id}/></CustomerAccess>
  </main>;
}
