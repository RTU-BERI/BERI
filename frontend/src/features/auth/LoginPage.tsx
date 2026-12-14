import {useState} from 'react';
import type {FormEvent} from 'react';
import {Link, Navigate, useLocation, useNavigate} from 'react-router-dom';
import {api, ApiError} from '../../shared/api/client';
import {useAuth} from './AuthProvider';
import {FormFeedback} from './FormFeedback';

export function LoginPage({register = false}: {register?: boolean}) {
  const auth = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const phone = String(fields.get('phone'));
    const password = String(fields.get('password'));
    setBusy(true);
    setError(null);
    try {
      if (auth.authenticated) return await auth.logout();
      if (register) {
        const confirm = fields.get('confirm');
        if (password !== confirm) throw new ApiError('validation_error', 'Пароли не совпадают.');
        await api('/api/auth/register/', 'POST', {phone, password, password_confirm: confirm});
        navigate('/login', {replace: true, state: {registered: true}});
        return;
      }
      await auth.login({phone, password});
      const returnTo: unknown = location.state?.returnTo;
      if (typeof returnTo === 'string' && /^(?:\/my-reservations|\/my-rentals|\/payment-methods|\/notifications|\/products\/[1-9]\d*(?:\?pickup_point=[1-9]\d*)?)$/.test(returnTo)) navigate(returnTo, {replace: true});
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('unknown', 'Повторите попытку.'));
    } finally {
      setBusy(false);
    }
  }

  if (register && auth.authenticated) return <Navigate to="/login" replace/>;
  if (auth.status === 'loading' || auth.loadError) return <section className="panel">
    <p role="status">{auth.loadError ?? 'Проверяем сессию…'}</p>
    {auth.loadError && <button onClick={auth.refresh}>Повторить проверку</button>}
  </section>;
  const user = auth.user;
  const action = user ? 'Выйти' : register ? 'Зарегистрироваться' : 'Войти';
  return <section className="panel">
    <span className="eyebrow">{user ? 'ВАШ АККАУНТ' : register ? 'НАЧНЁМ ЗНАКОМСТВО' : 'С ВОЗВРАЩЕНИЕМ'}</span>
    <h1>{user ? 'Вы вошли' : register ? 'Создать аккаунт' : 'Войти в БЕРИ'}</h1>
    {user && <><p className="intro">{user.phone}</p>
      <p>{user.account_type === 'employee' ? 'Сотрудник пункта выдачи' : 'Клиент'}</p>
      <p>{user.phone_verified ? 'Телефон подтверждён' : 'Телефон не подтверждён.'}</p></>}
    {register && <p className="feedback">SMS не отправляется. Телефон останется неподтверждённым.</p>}
    {!user && location.state?.registered && <p role="status">Аккаунт создан. Теперь войдите с номером телефона и паролем.</p>}
    {auth.notice && <p role="status">{auth.notice}</p>}
    <FormFeedback error={error}/>
    <form onSubmit={submit}>
      {!user && <>
        <label>Телефон<input type="tel" autoComplete="username" name="phone" required placeholder="+7 (999) 123-45-67"/></label>
        <label>Пароль<input type="password" autoComplete={register ? 'new-password' : 'current-password'} name="password" required/></label>
        {register && <label>Повторите пароль<input type="password" autoComplete="new-password" name="confirm" required/></label>}
      </>}
      <button disabled={busy}>{busy ? 'Подождите…' : action}</button>
    </form>
    {!user && <p className="switch">{register ? <Link to="/login">Войти</Link>
      : <Link to="/register">Зарегистрироваться</Link>}</p>}
  </section>;
}
