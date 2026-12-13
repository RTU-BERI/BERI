import {PaymentMethodsPage} from './features/payment-methods/PaymentMethodsPage';
import {EmployeePage} from './features/employee/EmployeePage';
import {Link, Navigate, NavLink, Outlet, Route, Routes} from 'react-router-dom';
import {LoginPage} from './features/auth/LoginPage';
import {RegisterPage} from './features/auth/RegisterPage';
import {useAuth} from './features/auth/AuthProvider';
import {CatalogPage} from './features/catalog/CatalogPage';
import {ProductPage} from './features/product/ProductPage';
import {useEffect, useState} from 'react';
import {getUnreadCount} from './features/notifications/api';
import {MyReservationsPage} from './features/reservations/MyReservationsPage';
import {clearReservationOperations} from './features/reservations/operations';
import {MyRentalsPage} from './features/rentals/MyRentalsPage';
import {clearDebtOperations} from './features/rentals/operations';
import {NotificationsPage} from './features/notifications/NotificationsPage';

function AuthLayout() {
  return <main><aside><p className="eyebrow">МЕНЬШЕ ПОКУПОК. БОЛЬШЕ ВОЗМОЖНОСТЕЙ.</p><h2>Бери для дела.<br/>Возвращай<br/><em>без забот.</em></h2><p>Нужные вещи — тогда, когда они нужны.</p><div className="graphic" aria-hidden="true"><span>Б</span><i>↗</i></div></aside><Outlet/></main>;
}

export function App() {
  const auth = useAuth();
  const [unreadCount, setUnreadCount] = useState(0);

useEffect(() => {
  if (!auth.authenticated || auth.user?.account_type !== 'customer') {
    setUnreadCount(0);
    return;
  }

  let active = true;

  const loadUnreadCount = async () => {
    try {
      const result = await getUnreadCount();
      if (active) {
        setUnreadCount(result.unread_count);
      }
    } catch {
      if (active) {
        setUnreadCount(0);
      }
    }
  };

  void loadUnreadCount();

  const handleUpdate = () => {
    void loadUnreadCount();
  };

  window.addEventListener('focus', handleUpdate);
  window.addEventListener('notifications-updated', handleUpdate);

  return () => {
    active = false;
    window.removeEventListener('focus', handleUpdate);
    window.removeEventListener('notifications-updated', handleUpdate);
  };
}, [auth.authenticated, auth.user?.id, auth.user?.account_type]);
  useEffect(() => {clearReservationOperations(); clearDebtOperations();}, [auth.user?.id]);
  return <><header><Link className="brand" to="/catalog">БЕРИ<span>на время</span></Link>
    <nav aria-label="Основная навигация"><NavLink to="/catalog">Каталог</NavLink>{auth.authenticated && auth.user?.account_type === 'customer' && <>
  <NavLink to="/my-reservations">Мои бронирования</NavLink>
  <NavLink to="/my-rentals">Мои аренды</NavLink>
  <NavLink to="/payment-methods">Способы оплаты</NavLink>
  <NavLink to="/notifications">
    Уведомления
    {unreadCount > 0 && (
      <span className="notification-badge">
        {unreadCount > 99 ? '99+' : unreadCount}
      </span>
    )}
  </NavLink>
</>}<NavLink to="/login">{auth.authenticated ? 'Мой аккаунт' : 'Войти'}</NavLink>{!auth.authenticated && <NavLink to="/register">Регистрация</NavLink>}</nav>
    <span className="demo-tag">Локальная демонстрация</span></header>
    {auth.authenticated && auth.user?.account_type === 'employee' && <nav className="employee-entry" aria-label="Рабочее место"><NavLink to="/employee/reservations">Выдача товаров →</NavLink>{' · '}<NavLink to="/employee/rentals">Возврат товаров →</NavLink></nav>}
    <Routes>
      <Route path="/employee/reservations/*" element={<EmployeePage/>}/>
      <Route path="/employee/rentals/*" element={<EmployeePage section="return"/>}/>
      <Route path="/catalog" element={<CatalogPage/>}/>
      <Route path="/products/:id" element={<ProductPage/>}/>
      <Route path="/my-reservations" element={<MyReservationsPage/>}/>
      <Route path="/payment-methods" element={<PaymentMethodsPage/>}/>
      <Route path="/my-rentals" element={<MyRentalsPage/>}/>
      <Route path="/notifications" element={<NotificationsPage/>}/>
      <Route element={<AuthLayout/>}><Route path="/login" element={<LoginPage/>}/><Route path="/register" element={<RegisterPage/>}/></Route>
      <Route path="*" element={<Navigate to="/catalog" replace/>}/>
    </Routes>
    <footer>БЕРИ · Вещи для жизни, без лишних покупок</footer></>;
}
