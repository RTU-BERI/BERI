import {useEffect, useState} from 'react';
import {Link} from 'react-router-dom';
import {useAuth} from '../auth/AuthProvider';
import {api, ApiError} from '../../shared/api/client';

type Method = {id: string; brand: string | null; last4: string | null;
  is_default: boolean; status: 'active' | 'inactive'; verification_status: string};

function Methods() {
  const [methods, setMethods] = useState<Method[] | null>(null);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let current = true;
    setLoading(true);
    api<Method[]>('/api/payment-methods/').then(rows => {if (current) setMethods(rows);})
      .catch(() => {if (current) setError('Не удалось загрузить способы оплаты.');})
      .finally(() => {if (current) setLoading(false);});
    return () => {current = false;};
  }, [revision]);

  async function change(path: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/api/payment-methods/${path}`, 'POST', {});
      setNotice(path ? 'Способ оплаты обновлён.' : 'Тестовое средство добавлено. Выберите его основным.');
    } catch (cause) {
      setError(cause instanceof ApiError && [400, 403, 404, 409].includes(cause.status)
        ? cause.message : 'Результат операции неизвестен. Обновите список перед повтором.');
    } finally {setBusy(false); setRevision(value => value + 1);}
  }
  return <>
    <p>Только учебные средства и sandbox-оплата. Настоящие данные карты не вводятся.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {loading && <p role="status">Загрузка способов оплаты…</p>}
    <button disabled={busy || loading} onClick={() => void change('')}>Добавить тестовое средство</button>{' '}
    <button className="secondary-button" disabled={busy || loading}
      onClick={() => {setError(''); setRevision(value => value + 1);}}>Обновить список</button>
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
    {auth.status === 'loading' || auth.loadError ? <p role="status">{auth.loadError ?? 'Проверяем сессию…'}</p>
      : !auth.authenticated ? <p>Для управления средствами <Link to="/login" state={{returnTo: '/payment-methods'}}>войдите в аккаунт</Link>.</p>
      : auth.user?.account_type !== 'customer' ? <p role="alert">Раздел доступен только клиентам.</p>
      : <Methods key={auth.user.id}/>}
  </section></main>;
}
