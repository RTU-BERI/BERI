import {CustomerAccess} from './features/auth/CustomerAccess';
import {PaymentMethodsPage} from './features/payment-methods/PaymentMethodsPage';
import {EmployeePage} from './features/employee/EmployeePage';
import {Link, Navigate, NavLink, Outlet, Route, Routes} from 'react-router-dom';
import {LoginPage} from './features/auth/LoginPage';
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
  return <main><aside><p className="eyebrow">МЕНЬШЕ ПОКУПОК. БОЛЬШЕ ВОЗМОЖНОСТЕЙ.</p><h2>Бери для дела.<br/>Возвращай<br/><em>без забот.</em></h2><p>Нужные вещи — тогда, когда они нужны.</p></aside><Outlet/></main>;
}

export function App() {
  const auth = useAuth();
  const [unreadCount, setUnreadCount] = useState(0);

  const customerId = auth.authenticated && auth.user?.account_type === 'customer' ? auth.user.id : null;
  useEffect(() => {
    setUnreadCount(0);
    if (!customerId) return;
    let active = true;
    let version = 0;
    const refresh = () => {
      const current = ++version;
      void getUnreadCount().then(result => {
        if (active && current === version) setUnreadCount(result.unread_count);
      }).catch(() => {if (active && current === version) setUnreadCount(0);});
    };
    refresh();
    window.addEventListener('focus', refresh);
    window.addEventListener('notifications-updated', refresh);
    return () => {
      active = false;
      window.removeEventListener('focus', refresh);
      window.removeEventListener('notifications-updated', refresh);
    };
  }, [customerId]);
  useEffect(() => {clearReservationOperations(); clearDebtOperations();}, [auth.user?.id]);
  return <><header><Link className="brand" to="/catalog">БЕРИ<span>на время</span></Link>
    <nav aria-label="Основная навигация"><NavLink to="/catalog">Каталог</NavLink>{customerId && <>
        <NavLink to="/my-reservations">Мои бронирования</NavLink>
        <NavLink to="/my-rentals">Мои аренды</NavLink>
        <NavLink to="/payment-methods">Способы оплаты</NavLink>
        <NavLink to="/notifications">Уведомления
          {unreadCount > 0 && <span className="notification-badge">{unreadCount > 99 ? '99+' : unreadCount}</span>}
        </NavLink>
      </>}
      <NavLink to="/login">{auth.authenticated ? 'Мой аккаунт' : 'Войти'}</NavLink>
      {!auth.authenticated && <NavLink to="/register">Регистрация</NavLink>}
    </nav>
    <span className="demo-tag">Локальная демонстрация</span></header>
    {auth.authenticated && auth.user?.account_type === 'employee' && <nav className="employee-entry" aria-label="Рабочее место"><NavLink to="/employee/reservations">Выдача товаров →</NavLink>{' · '}<NavLink to="/employee/rentals">Возврат товаров →</NavLink></nav>}
    <Routes>
      <Route path="/employee/reservations/*" element={<EmployeePage/>}/>
      <Route path="/employee/rentals/*" element={<EmployeePage section="return"/>}/>
      <Route path="/catalog" element={<CatalogPage/>}/>
      <Route path="/products/:id" element={<ProductPage/>}/>
      <Route element={<CustomerAccess><Outlet key={customerId}/></CustomerAccess>}>
        <Route path="/my-reservations" element={<MyReservationsPage/>}/>
        <Route path="/payment-methods" element={<PaymentMethodsPage/>}/>
        <Route path="/my-rentals" element={<MyRentalsPage/>}/>
        <Route path="/notifications" element={<NotificationsPage/>}/>
      </Route>
      <Route element={<AuthLayout/>}><Route path="/login" element={<LoginPage/>}/><Route path="/register" element={<LoginPage key="register" register/>}/></Route>
      <Route path="*" element={<Navigate to="/catalog" replace/>}/>
    </Routes>
    <footer>БЕРИ · Вещи для жизни, без лишних покупок</footer></>;
}
