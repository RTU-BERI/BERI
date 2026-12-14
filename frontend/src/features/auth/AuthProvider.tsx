import {createContext, useCallback, useContext, useEffect, useRef, useState} from 'react';
import type {ReactNode} from 'react';
import {api} from '../../shared/api/client';

type User = {id: string; phone: string; account_type: 'customer' | 'employee'; phone_verified: boolean};
type Session = {authenticated: boolean; user: User | null};
type LoginInput = {phone: string; password: string};
const anonymous: Session = {authenticated: false, user: null};
type Auth = Session & {status: 'loading' | 'authenticated' | 'anonymous'; loadError: string | null; notice: string | null;
  refresh: () => Promise<void>; login: (input: LoginInput) => Promise<void>; logout: () => Promise<void>};
const Context = createContext<Auth | undefined>(undefined);
export function AuthProvider({children}: {children: ReactNode}) {
  const [session, setSession] = useState<Session>();
  const status = !session ? 'loading' : session.authenticated ? 'authenticated' : 'anonymous';
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const generation = useRef(0);
  const actionPending = useRef(false);
  const previousAuthenticated = useRef(false);
  const accept = useCallback((next: Session) => {
    if (previousAuthenticated.current && !next.authenticated) setNotice('Сессия завершилась. Войдите снова.');
    previousAuthenticated.current = next.authenticated;
    setSession(next); setLoadError(null);
  }, []);
  const refresh = useCallback(async () => {
    if (actionPending.current) return;
    const id = ++generation.current;
    try {const next = await api<Session>('/api/auth/me/'); if (id === generation.current) accept(next);}
    catch {if (id === generation.current) setLoadError('Не удалось проверить сессию. Повторите попытку.');}
  }, [accept]);
  useEffect(() => {
    void refresh();
    const onFocus = () => {void refresh();};
    window.addEventListener('focus', onFocus); window.addEventListener('beri:session-expired', onFocus);
    return () => {++generation.current; window.removeEventListener('focus', onFocus); window.removeEventListener('beri:session-expired', onFocus);};
  }, [refresh]);
  async function change(input?: LoginInput) {
    actionPending.current = true;
    const id = ++generation.current;
    try {
      let next = anonymous;
      if (input) next = await api<Session>('/api/auth/login/', 'POST', input);
      else await api<void>('/api/auth/logout/', 'POST', {});
      if (id === generation.current) {
        accept(next);
        setNotice(null);
      }
    } finally {
      actionPending.current = false;
    }
  }
  return <Context.Provider value={{...(session ?? anonymous), status, loadError, notice, refresh,
    login: change, logout: () => change()}}>{children}</Context.Provider>;
}
export function useAuth() {const value = useContext(Context); if (!value) throw new Error('useAuth requires AuthProvider'); return value;}
