import {useCallback, useEffect, useRef, useState} from 'react';
import {api} from '../../shared/api/client';
import {contractError, date, invalid, moscowTime, record} from '../contracts/api';
import '../contracts/contracts.css';

type Binding = {linked: boolean; linked_at: string | null};
function readBinding(v: unknown): Binding {
  if (!record(v) || typeof v.linked !== 'boolean' || !(v.linked_at === null || date(v.linked_at))
    || !(v.telegram_user_id === null || typeof v.telegram_user_id === 'number' && Number.isSafeInteger(v.telegram_user_id) && v.telegram_user_id > 0)) invalid();
  return {linked: v.linked, linked_at: v.linked_at};
}
export function validTelegramLink(link: unknown): link is string {
  if (typeof link !== 'string') return false;
  try {
    const url = new URL(link);
    return url.protocol === 'https:' && url.hostname === 't.me' && !url.port && !url.username && !url.password && !url.hash
      && /^\/[A-Za-z0-9_]{5,32}$/.test(url.pathname) && [...url.searchParams.keys()].length === 1
      && /^[A-Za-z0-9_-]{43}$/.test(url.searchParams.get('start') ?? '');
  } catch {return false;}
}
export function TelegramBinding() {
  const [binding, setBinding] = useState<Binding | null>(null); const [link, setLink] = useState<{link: string; expires_at: string} | null>(null);
  const [error, setError] = useState(''); const [notice, setNotice] = useState(''); const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false); const [now, setNow] = useState(Date.now()); const generation = useRef(0); const flight = useRef(false);
  const refresh = useCallback(async () => {
    if (flight.current) return;
    const g = ++generation.current; setError('');
    try {const v = readBinding(await api('/api/telegram/binding/')); if (g === generation.current) {setBinding(v); if (v.linked) setLink(null);}}
    catch (e) {if (g === generation.current) {setBinding(null); setError(contractError(e));}}
  }, []);
  useEffect(() => {void refresh(); window.addEventListener('focus', refresh); return () => {++generation.current; window.removeEventListener('focus', refresh);};}, [refresh]);
  useEffect(() => {if (!link) return; const timer = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(timer);}, [link]);
  async function mutate(unlink: boolean) {
    if (flight.current || (unlink && !confirm)) return; flight.current = true; const g = ++generation.current;
    setBusy(true); setError(''); setNotice(''); setLink(null);
    try {
      const v: unknown = await api(unlink ? '/api/telegram/unlink/' : '/api/telegram/link-token/', 'POST', {});
      if (g !== generation.current) return;
      if (unlink) {setBinding(readBinding(v)); setConfirm(false); setNotice('Telegram отвязан.');}
      else {if (!record(v) || !validTelegramLink(v.link) || !date(v.expires_at)) invalid(); setLink({link: v.link, expires_at: v.expires_at}); setNow(Date.now());}
    } catch (e) {if (g === generation.current) setError(contractError(e));}
    finally {flight.current = false; if (g === generation.current) setBusy(false);}
  }
  const expired = link && now >= Date.parse(link.expires_at);
  return <section className="telegram-binding" aria-labelledby="telegram-title"><h2 id="telegram-title">Telegram</h2>
    <p>Напоминания о сроке, документы и подтверждение продления — в личном чате с ботом.</p>
    {binding === null && !error && <p role="status">Проверяем привязку…</p>}
    {binding && <><p role="status">{binding.linked ? 'Telegram привязан' : 'Telegram не привязан'}{binding.linked_at && <> · {moscowTime(binding.linked_at)}</>}</p>
      {binding.linked ? <><label className="contract-check"><input type="checkbox" checked={confirm} disabled={busy} onChange={e => setConfirm(e.target.checked)}/>Подтверждаю отвязку Telegram</label><button disabled={busy || !confirm} onClick={() => void mutate(true)}>Отвязать Telegram</button></>
        : <button disabled={busy} onClick={() => void mutate(false)}>{link ? 'Создать новую ссылку' : 'Получить ссылку для привязки'}</button>}
    </>}
    {link && (expired ? <p role="status">Срок ссылки истёк. Создайте новую ссылку.</p> : <p><a href={link.link} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Открыть Telegram для привязки</a><br/>Действует до {moscowTime(link.expires_at)}. Подтвердите привязку в личном чате и обновите статус.</p>)}
    <button disabled={busy} onClick={() => void refresh()}>Обновить статус Telegram</button>
    {busy && <p role="status">Выполняем запрос…</p>}{notice && <p role="status">{notice}</p>}{error && <p role="alert" className="feedback error">{error}</p>}
  </section>;
}
