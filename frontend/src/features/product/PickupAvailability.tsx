import {useEffect, useState} from 'react';
import {getPickupPoints, getProductAvailability} from './api';
import type {PickupPoint, ProductAvailability} from './types';

export function PickupAvailability({productId, selectedId, onSelectedIdChange, onPointChange, refreshKey, locked}: {
  productId: number; selectedId: string; onSelectedIdChange: (id: string) => void;
  onPointChange: (point: PickupPoint | undefined) => void; refreshKey: number; locked: boolean;
}) {
  const [data, setData] = useState<{points: PickupPoint[]; stock: ProductAvailability}>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    Promise.all([getPickupPoints(), getProductAvailability(productId)]).then(([points, stock]) => {
      if (active) setData({points, stock});
    }).catch(() => {
      if (active) {
        setData(undefined);
        setFailed(true);
      }
    });
    return () => {active = false;};
  }, [productId, retry, refreshKey]);

  const selectedPoint = data?.points.find(point => String(point.id) === selectedId);
  useEffect(() => {onPointChange(selectedPoint);}, [selectedPoint, onPointChange]);
  const count = data?.stock.pickup_points.find(point => point.pickup_point_id === selectedPoint?.id)?.available_count;

  return <section className="product-page__pickup" aria-labelledby="product-pickup-title">
    <h2 id="product-pickup-title">Пункт выдачи и наличие</h2>
    <label htmlFor="product-pickup">Выберите пункт выдачи</label>
    <select id="product-pickup" value={selectedPoint ? selectedId : ''}
      disabled={locked || !data?.points.length} onChange={event => onSelectedIdChange(event.target.value)}>
      <option value="">Выберите пункт выдачи</option>
      {data?.points.map(point => <option key={point.id} value={point.id}>{point.name}</option>)}
    </select>
    {!failed && !data && <p role="status">Загрузка наличия…</p>}
    {failed && <div className="feedback error" role="alert">
      <p>Не удалось загрузить пункты выдачи и наличие.</p>
      <button type="button" onClick={() => setRetry(value => value + 1)}>Обновить наличие</button>
    </div>}
    {data?.points.length === 0 && <p>Пункты выдачи пока не добавлены.</p>}
    {selectedPoint && <><p className="product-page__address">{selectedPoint.address}</p>
      <p className="feedback" role="status">{count === undefined ? 'Данные о наличии в этом пункте недоступны.'
        : count === 0 ? 'Нет в наличии' : `Свободных экземпляров: ${count}`}</p>
    </>}
  </section>;
}
