import type {ReactNode} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {useAuth} from '../auth/AuthProvider';

export function ContractAccess({children}: {children: (account: string) => ReactNode}) {
  const auth = useAuth(); const location = useLocation();
  if (auth.status === 'loading') return <><p role="status">Проверяем сессию…</p>{auth.loadError && <><p role="alert">{auth.loadError}</p><button onClick={() => void auth.refresh()}>Повторить проверку</button></>}</>;
  if (!auth.user) return <><p>Для оформления договора войдите в аккаунт клиента.</p><Link to="/login" state={{returnTo: location.pathname + location.search}}>Войти для оформления</Link></>;
  if (auth.user.account_type !== 'customer') return <p role="alert">Оформление договоров доступно только клиентам.</p>;
  return children(String(auth.user.id));
}
