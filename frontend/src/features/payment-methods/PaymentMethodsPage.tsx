import {useLoad} from '../../shared/useLoad';
import {useState} from 'react';
import {useAuth} from '../auth/AuthProvider';
import {CustomerAccess} from '../auth/CustomerAccess';
import {api, ApiError} from '../../shared/api/client';

type Method = {id: string; brand: string | null; last4: string | null;
  is_default: boolean; status: 'active' | 'inactive'; verification_status: string};

function Methods() {
  const {data: methods, loading, refresh, error: loadError} = useLoad(
    () => api<Method[]>('/api/payment-methods/'), () => 'Не удалось загрузить способы оплаты.',
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function change(path: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/api/payment-methods/${path}`, 'POST', {});
      setNotice(path ? 'Способ оплаты обновлён.' : 'Тестовое средство добавлено. Выберите его основным.');
    } catch (cause) {
      setError(cause instanceof ApiError && [400, 403, 404, 409].includes(cause.status)
        ? cause.message : 'Результат операции неизвестен. Обновите список перед повтором.');
    } finally {setBusy(false); void refresh();}
  }
  return <>
    <p>Только учебные средства и sandbox-оплата. Настоящие данные карты не вводятся.</p>
    {(error || loadError) && <p role="alert">{error || loadError}</p>}{notice && <p role="status">{notice}</p>}
    {loading && <p role="status">Загрузка способов оплаты…</p>}
    <button disabled={busy || loading || !methods} onClick={() => void change('')}>Добавить тестовое средство</button>{' '}
    <button className="secondary-button" disabled={busy || loading}
      onClick={() => {setError(''); void refresh();}}>Обновить список</button>
    {methods?.length === 0 && <p>Способы оплаты пока не подключены.</p>}
    {methods?.map(method => <article key={method.id} aria-label={`Способ оплаты ${method.id}`}>
      <h2>{method.brand ?? 'Платёжное средство'} {method.last4 ? `•••• ${method.last4}` : method.id.slice(0, 8)}</h2>
      <p>{method.status === 'active' ? 'Активно' : 'Отключено'} · {method.verification_status === 'confirmed' ? 'Подтверждено' : 'Не подтверждено'}
        {method.is_default && ' · Основное'}</p>
      {method.status === 'active' && <>
        {!method.is_default && method.verification_status === 'confirmed' && <button disabled={busy || loading}
          onClick={() => void change(`${method.id}/default/`)}>Сделать основным</button>}{' '}
        <button className="secondary-button" disabled={busy || loading}
          onClick={() => void change(`${method.id}/deactivate/`)}>Отключить</button>
      </>}
    </article>)}
  </>;
}

export function PaymentMethodsPage() {
  const auth = useAuth();
  return <main className="rentals-page"><section><h1>Способы оплаты</h1>
    <CustomerAccess><Methods key={auth.user?.id}/></CustomerAccess>
  </section></main>;
}
