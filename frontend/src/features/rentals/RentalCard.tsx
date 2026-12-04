import {useEffect, useState} from 'react';
import {Link} from 'react-router-dom';
import type {Product} from '../catalog/types';
import {ProductImage} from '../product/ProductImage';
import type {PickupPoint} from '../product/types';
import {formatDecimal} from '../product/format';
import {clockNow, formatReservationDate} from '../reservations/api';
import type {Clock} from '../reservations/types';
import {PaymentState} from './PaymentState';
import type {Rental} from './types';

function Duration({rental, clock}: {rental: Rental; clock: Clock}) {
  const [now, setNow] = useState(() => clockNow(clock));
  useEffect(() => {
    setNow(clockNow(clock));
    if (rental.status !== 'active') return;
    const timer = window.setInterval(() => setNow(clockNow(clock)), 1000);
    return () => window.clearInterval(timer);
  }, [rental.status, clock]);
  const end = rental.ended_at ? Date.parse(rental.ended_at) : now;
  const seconds = Math.max(0, Math.floor((end - Date.parse(rental.started_at)) / 1000));
  return <>{Math.floor(seconds / 86400)} д {Math.floor(seconds / 3600) % 24} ч {Math.floor(seconds / 60) % 60} мин {seconds % 60} с
    {rental.status === 'active' && <span className="rental-muted"> · ориентировочно, {clock.source === 'server' ? 'по времени сервера' : 'по времени устройства'}</span>}</>;
}

export function RentalCard({rental, product, point, clock}: {rental: Rental; product?: Product; point?: PickupPoint; clock: Clock}) {
  const name = product?.name ?? `Товар № ${rental.product_id}`;
  return <article className="rental-card" aria-label={`Аренда ${rental.id}`}>
    <ProductImage image={product?.image_url ?? null} name={name}/>
    <div><h3><Link to={`/products/${rental.product_id}`}>{name}</Link></h3>
      <p className="rental-muted">Аренда № {rental.id}</p>
      <p>Статус аренды: <strong>{rental.status === 'active' ? 'Активна' : 'Завершена'}</strong></p>
      <p>{point?.name ?? `Пункт выдачи № ${rental.pickup_point_id}`}</p>
      <p className="rental-muted">{point?.address ?? 'Адрес пункта выдачи сейчас недоступен.'}</p>
      <dl><div><dt>Начало аренды</dt><dd><time dateTime={rental.started_at}>{formatReservationDate(rental.started_at)}</time></dd></div>
        {rental.ended_at && <div><dt>Окончание аренды</dt><dd><time dateTime={rental.ended_at}>{formatReservationDate(rental.ended_at)}</time></dd></div>}
        <div><dt>Длительность</dt><dd><Duration rental={rental} clock={clock}/></dd></div>
        <div><dt>Тариф при выдаче</dt><dd>{formatDecimal(rental.hourly_rate_applied, false)} ₽/час</dd></div>
        <div><dt>Итоговая сумма</dt><dd>{rental.final_amount === null
          ? rental.contract_id ? 'Стоимость оплаченных периодов указана в договоре' : rental.status === 'active' ? 'Будет определена после возврата' : 'Итоговая стоимость недоступна'
          : `${formatDecimal(rental.final_amount, false)} ₽`}</dd></div></dl>
      {rental.contract_id && <p>Оплата и сроки — в <Link to={`/my-contracts/${rental.contract_id}`}>договоре аренды</Link>.</p>}
      {!rental.contract_id && rental.status === 'completed' && <section aria-label="Результат и история тестовой оплаты">
        <h4>Тестовая оплата</h4>
        <PaymentState status={rental.payments.at(-1)?.status ?? null}/>
        {rental.payments.length > 0 && <details><summary>История попыток оплаты ({rental.payments.length})</summary>
          <ol>{rental.payments.map(payment => <li key={payment.id}><time dateTime={payment.created_at}>{formatReservationDate(payment.created_at)}</time>
            {' · '}{formatDecimal(payment.amount, false)} ₽ — {payment.status === 'pending' ? 'Ожидание результата' : payment.status === 'succeeded' ? 'Подтверждена' : 'Отклонена'}</li>)}</ol>
        </details>}
        <p>Долг: {rental.debt ? rental.debt.status === 'paid' ? 'Погашен' : 'Открыт' : 'Не зарегистрирован'}
          {rental.debt && <> · {formatDecimal(rental.debt.amount, false)} ₽ · <a href={`#debt-${rental.debt.id}`}>Перейти к долгу</a></>}</p>
        <p className="rental-muted">Аренда завершена. Отказ или ожидание оплаты не возобновляют её.</p>
      </section>}
    </div>
  </article>;
}
