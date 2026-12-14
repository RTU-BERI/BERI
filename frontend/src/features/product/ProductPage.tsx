import {useState} from 'react';
import {Link, useParams, useSearchParams} from 'react-router-dom';
import {useLoad} from '../../shared/useLoad';
import {ApiError} from '../../shared/api/client';
import {getProduct, getPickupPoints, getProductAvailability} from '../catalog/api';
import {formatDecimal} from './format';
import {ProductImage} from './ProductImage';
import {CreateReservation} from '../reservations/CreateReservation';
import './product.css';

function NotFound() {
  return <div className="catalog-state"><h1>Товар не найден</h1><p>Возможно, ссылка устарела. Выберите другой товар в каталоге.</p>
    <p><Link to="/catalog">Вернуться в каталог</Link></p>
  </div>;
}

function ProductContent({id}: {id: number}) {
  const {data: product, loading, refresh, error} = useLoad(() => getProduct(id),
    cause => cause instanceof ApiError && cause.status === 404 ? '404' : 'Не удалось загрузить товар');
  const stock = useLoad(() => Promise.all([getPickupPoints(), getProductAvailability(id)]),
    () => 'Не удалось загрузить пункты выдачи и наличие.');
  const [params, setParams] = useSearchParams();
  const [locked, setLocked] = useState(false);
  const selectedId = params.get('pickup_point') ?? '';
  const points = stock.data?.[0];
  const selectedPoint = points?.find(point => String(point.id) === selectedId);
  const count = stock.data?.[1].pickup_points.find(row => row.pickup_point_id === selectedPoint?.id)?.available_count;

  if (loading) return <div className="catalog-state" role="status">Загрузка товара…</div>;
  if (!product) return error === '404' ? <NotFound/> : <div className="catalog-state error" role="alert">
    <h1>{error}</h1><button onClick={refresh}>Повторить загрузку товара</button>
    <Link to="/catalog">Вернуться в каталог</Link>
  </div>;
  return <>
    <div className="product-page__summary">
      <ProductImage image={product.image_url} name={product.name}/>
      <div className="product-page__panel">
        <p className="product-category">{product.category.name}</p><h1>{product.name}</h1>
        {(product.brand || product.model) && <p className="product-model">{[product.brand, product.model].filter(Boolean).join(' · ')}</p>}
        <section className="product-page__description" aria-labelledby="product-description-title">
          <h2 id="product-description-title">Описание</h2>
          <p>{product.description?.trim() ? product.description : 'Описание пока не добавлено.'}</p>
        </section>
        <section className="product-page__tariff" aria-labelledby="product-tariff-title">
          <h2 id="product-tariff-title">Стоимость аренды</h2>
          {product.tariff ? <p className="product-page__price">{formatDecimal(product.tariff.hourly_rate, false)} <span>₽/час</span></p>
            : <p className="product-page__muted">Стоимость аренды сейчас недоступна.</p>}
        </section>
        <section className="product-page__pickup" aria-labelledby="product-pickup-title">
          <h2 id="product-pickup-title">Пункт выдачи и наличие</h2>
          <label htmlFor="product-pickup">Выберите пункт выдачи</label>
          <select id="product-pickup" value={selectedPoint ? selectedId : ''} disabled={locked || !points?.length}
            onChange={event => setParams({pickup_point: event.target.value}, {replace: true})}>
            <option value="">Выберите пункт выдачи</option>
            {points?.map(point => <option key={point.id} value={point.id}>{point.name}</option>)}
          </select>
          {stock.loading && <p role="status">Загрузка наличия…</p>}
          {stock.error && <div role="alert">{stock.error}<button onClick={stock.refresh}>Обновить наличие</button></div>}
          {points?.length === 0 && <p>Пункты выдачи пока не добавлены.</p>}
          {selectedPoint && <><p className="product-page__address">{selectedPoint.address}</p>
            {selectedPoint.working_hours?.map(row => <p key={row.weekday}>
              {['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'][row.weekday - 1]} · {row.opens_at.slice(0, 5)}–{row.closes_at.slice(0, 5)}
            </p>)}
            <p className="feedback" role="status">{count === undefined ? 'Данные о наличии недоступны.'
              : count === 0 ? 'Нет в наличии' : `Свободных экземпляров: ${count}`}</p></>}
        </section>
        <CreateReservation product={product} point={selectedPoint} onCreated={stock.refresh} onLock={setLocked}/>
      </div>
    </div>
    <div className="product-page__sections">
      <section className="product-page__panel">
        <h2>Характеристики</h2>
        {product.attributes.length ? <dl className="product-page__attributes">
          {product.attributes.map((row, index) => <div key={index}>
            <dt>{row.name}</dt>
            <dd>{row.value_boolean !== null ? (row.value_boolean ? 'Да' : 'Нет')
              : row.value_number !== null ? formatDecimal(row.value_number) : row.value_text || 'Не указано'}
              {row.unit && ` ${row.unit}`}</dd>
          </div>)}
        </dl> : <p>Характеристики пока не указаны.</p>}
      </section>
      {product.components.length > 0 && <section className="product-page__panel">
        <h2>Комплектация</h2>
        <ul className="product-page__components">{product.components.map((row, index) =>
          <li key={index}><span>{row.name}</span><span>{row.quantity} шт.</span></li>)}</ul>
      </section>}
    </div>
  </>;
}

export function ProductPage() {
  const {id = ''} = useParams();
  const productId = /^[1-9]\d*$/.test(id) ? Number(id) : NaN;
  return <main className="product-page">
    <div className="product-page__back"><Link to="/catalog">← В каталог</Link></div>
    {Number.isSafeInteger(productId) ? <ProductContent key={id} id={productId}/> : <NotFound/>}
  </main>;
}
