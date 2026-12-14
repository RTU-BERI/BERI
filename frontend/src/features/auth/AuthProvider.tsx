import {createContext, useContext, useEffect, useState} from 'react';
import type {ReactNode} from 'react';
import {api} from '../../shared/api/client';

type User = {id: string; phone: string; account_type: 'customer' | 'employee'; phone_verified: boolean};
type Session = {authenticated: boolean; user: User | null};
type Auth = Session & {
  status: 'loading' | 'ready'; loadError: string; refresh: () => void;
  login: (input: {phone: string; password: string}) => Promise<void>; logout: () => Promise<void>;
};
const Context = createContext<Auth | null>(null);
const anonymous = {authenticated: false, user: null};

export function AuthProvider({children}: {children: ReactNode}) {
  const [session, setSession] = useState<Session>();
  const [loadError, setError] = useState('');
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion(n => n + 1);
  useEffect(() => {
    let active = true;
    setError('');
    api<Session>('/api/auth/me/').then(data => {if (active) setSession(data);})
      .catch(() => {if (active) setError('Не удалось проверить сессию.');});
    window.addEventListener('beri:session-expired', refresh);
    return () => {active = false; window.removeEventListener('beri:session-expired', refresh);};
  }, [version]);

  return <Context.Provider value={{...(session ?? anonymous), status: session ? 'ready' : 'loading',
    loadError, refresh,
    login: async input => setSession(await api<Session>('/api/auth/login/', 'POST', input)),
    logout: async () => {await api('/api/auth/logout/', 'POST', {}); setSession(anonymous);},
  }}>{children}</Context.Provider>;
}

export const useAuth = () => useContext(Context)!;
