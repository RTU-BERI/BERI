import {EmployeePage} from './features/employee/EmployeePage';
import {Link, Navigate, NavLink, Outlet, Route, Routes} from 'react-router-dom';
import {LoginPage} from './features/auth/LoginPage';
import {RegisterPage} from './features/auth/RegisterPage';
import {useAuth} from './features/auth/AuthProvider';
import {CatalogPage} from './features/catalog/CatalogPage';
import {ProductPage} from './features/product/ProductPage';
import {useEffect} from 'react';
import {MyReservationsPage} from './features/reservations/MyReservationsPage';
import {clearReservationOperations} from './features/reservations/operations';
import {MyRentalsPage} from './features/rentals/MyRentalsPage';
import {clearDebtOperations} from './features/rentals/operations';
import {ContractsPage} from './features/contracts/ContractsPage';
import {synchronizeContractAccount} from './features/contracts/operations';

function AuthLayout() {
  return <main><aside><p className="eyebrow">МЕНЬШЕ ПОКУПОК. БОЛЬШЕ ВОЗМОЖНОСТЕЙ.</p><h2>Бери для дела.<br/>Возвращай<br/><em>без забот.</em></h2><p>Нужные вещи — тогда, когда они нужны.</p><div className="graphic" aria-hidden="true"><span>Б</span><i>↗</i></div></aside><Outlet/></main>;
}

export function App() {
  const auth = useAuth();
  useEffect(() => {clearReservationOperations(); clearDebtOperations();}, [auth.user?.id]);
  useEffect(() => {
    if (auth.status !== 'loading') synchronizeContractAccount(auth.user ? String(auth.user.id) : null);
  }, [auth.status, auth.user?.id]);
  return <><header><Link className="brand" to="/catalog">БЕРИ<span>на время</span></Link>
    <nav aria-label="Основная навигация"><NavLink to="/catalog">Каталог</NavLink>{auth.authenticated && auth.user?.account_type === 'customer' && <><NavLink to="/my-contracts">Мои договоры</NavLink><NavLink to="/my-reservations">Мои бронирования</NavLink><NavLink to="/my-rentals">Мои аренды</NavLink></>}<NavLink to="/login">{auth.authenticated ? 'Мой аккаунт' : 'Войти'}</NavLink>{!auth.authenticated && <NavLink to="/register">Регистрация</NavLink>}</nav>
    <span className="demo-tag">Локальная демонстрация</span></header>
    {auth.authenticated && auth.user?.account_type === 'employee' && <nav className="employee-entry" aria-label="Рабочее место"><NavLink to="/employee/reservations">Выдача товаров →</NavLink>{' · '}<NavLink to="/employee/rentals">Возврат товаров →</NavLink></nav>}
    <Routes>
      <Route path="/employee/reservations/*" element={<EmployeePage/>}/>
      <Route path="/employee/rentals/*" element={<EmployeePage section="return"/>}/>
      <Route path="/catalog" element={<CatalogPage/>}/>
      <Route path="/products/:id" element={<ProductPage/>}/>
      <Route path="/my-reservations" element={<MyReservationsPage/>}/>
      <Route path="/my-rentals" element={<MyRentalsPage/>}/>
      <Route path="/my-contracts" element={<ContractsPage/>}/>
      <Route path="/my-contracts/:id" element={<ContractsPage detail/>}/>
      <Route element={<AuthLayout/>}><Route path="/login" element={<LoginPage/>}/><Route path="/register" element={<RegisterPage/>}/></Route>
      <Route path="*" element={<Navigate to="/catalog" replace/>}/>
    </Routes>
    <footer>БЕРИ · Вещи для жизни, без лишних покупок</footer></>;
}
