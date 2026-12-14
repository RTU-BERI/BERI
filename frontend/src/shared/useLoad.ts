import {useCallback, useEffect, useRef, useState} from 'react';

// Один запрос на экран. При смене объекта или аккаунта React меняет key экрана.
export function useLoad<T>(read: () => Promise<T>, describe: (cause: unknown) => string, keepDataOnError = false) {
  const [data, setData] = useState<T>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const pending = useRef<Promise<boolean> | null>(null);

  const refresh = useCallback(() => {
    if (pending.current) return pending.current;
    setLoading(true);
    setError('');
    pending.current = read().then(value => {
      setData(value);
      return true;
    }).catch(cause => {
      if (!keepDataOnError) setData(undefined);
      setError(describe(cause));
      return false;
    }).finally(() => {
      pending.current = null;
      setLoading(false);
    });
    return pending.current;
  }, []);
  useEffect(() => {void refresh();}, [refresh]);
  return {data, setData, loading, error, setError, refresh};
}
