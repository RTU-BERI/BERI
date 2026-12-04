import {useEffect, useRef, useState} from 'react';
import {addresses, organizations} from '../integrations/api';
import type {Address, Organization} from '../integrations/api';
import {contractError} from './api';

export type Party = {type: 'individual' | 'organization'; input: Record<string, unknown>; validUntil: number};
export function PartyForm({phone, onChange, disabled}: {phone: string; onChange: (party: Party | null) => void; disabled: boolean}) {
  const [type, setType] = useState<'individual' | 'organization'>('individual');
  const [name, setName] = useState(''); const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<{address: Address; until: number} | null>(null);
  const [suggestions, setSuggestions] = useState<Address[]>([]); const [addressRevision, setAddressRevision] = useState(0);
  const [inn, setInn] = useState(''); const [orgs, setOrgs] = useState<Organization[]>([]); const [organization, setOrganization] = useState('');
  const [confirmed, setConfirmed] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const generation = useRef(0); const suggestionsUntil = useRef(0);
  useEffect(() => () => {++generation.current;}, []);
  useEffect(() => {
    const g = ++generation.current; setSuggestions([]); setError(''); setBusy(false);
    if (type !== 'individual' || selected || query.trim().length < 3 || query.trim().length > 200) return;
    const timer = window.setTimeout(() => {
      const requestedAt = Date.now();
      setBusy(true); addresses(query.trim()).then(rows => {if (generation.current === g) {suggestionsUntil.current = requestedAt + 900000; setSuggestions(rows); if (!rows.length) setError('Адреса не найдены. Уточните запрос.');}})
        .catch(e => {if (generation.current === g) setError(contractError(e));}).finally(() => {if (generation.current === g) setBusy(false);});
    }, 350);
    return () => {window.clearTimeout(timer); ++generation.current;};
  }, [type, query, selected, addressRevision]);
  useEffect(() => {
    const valid = name.trim().length > 0 && (type === 'individual' ? selected : organization && confirmed);
    onChange(valid ? {type, input: type === 'individual' ? {full_name: name.trim(), address_token: selected!.address.address_token}
      : {organization_id: organization, representative_name: name.trim(), confirmed: true}, validUntil: type === 'individual' ? selected!.until : Infinity} : null);
  }, [type, name, selected, organization, confirmed, onChange]);
  useEffect(() => {
    if (!selected) return;
    const timer = window.setTimeout(() => {setSelected(null); setSuggestions([]); setError('Срок подтверждения адреса истёк. Выберите адрес заново.');}, Math.max(0, selected.until - Date.now()));
    return () => window.clearTimeout(timer);
  }, [selected]);
  useEffect(() => {
    if (!suggestions.length) return;
    const timer = window.setTimeout(() => {setSuggestions([]); setError('Срок подтверждения адреса истёк. Обновите подсказки.');}, Math.max(0, suggestionsUntil.current - Date.now()));
    return () => window.clearTimeout(timer);
  }, [suggestions]);
  async function searchOrganization() {
    const g = ++generation.current; setBusy(true); setError(''); setOrgs([]); setOrganization(''); setConfirmed(false);
    try {const rows = await organizations(inn); if (generation.current === g) {setOrgs(rows); if (!rows.length) setError('Организация не найдена. Проверьте ИНН.');}}
    catch (e) {if (generation.current === g) setError(contractError(e));}
    finally {if (generation.current === g) setBusy(false);}
  }
  return <fieldset disabled={disabled} className="contract-party"><legend>Сторона договора</legend>
    <label>Тип арендатора<select value={type} onChange={e => {setType(e.target.value as typeof type); setName(''); setSelected(null); setQuery(''); setOrgs([]); setOrganization(''); setConfirmed(false);}}>
      <option value="individual">Физическое лицо</option><option value="organization">Юридическое лицо</option></select></label>
    <label>{type === 'individual' ? 'ФИО' : 'ФИО представителя'}<input required maxLength={200} value={name} onChange={e => setName(e.target.value)}/></label>
    <p>Телефон аккаунта: {phone}</p>
    {type === 'individual' ? <>
      <label>Адрес<input autoComplete="off" maxLength={200} value={query} onChange={e => {setQuery(e.target.value); setSelected(null);}} aria-describedby="contract-address-help"/></label>
      <p id="contract-address-help">Введите от 3 символов и выберите подтверждённую подсказку. Она действует 15 минут.</p>
      {selected && <p role="status">Адрес выбран: {selected.address.value}</p>}
      {suggestions.length > 0 && <ul aria-label="Подсказки адреса">{suggestions.map((row, i) => <li key={i}><button type="button" onClick={() => {if (Date.now() >= suggestionsUntil.current) {setSuggestions([]); setError('Срок подтверждения адреса истёк. Обновите подсказки.'); return;} setSelected({address: row, until: suggestionsUntil.current}); setQuery(row.value); setSuggestions([]);}}>{row.value}</button></li>)}</ul>}
      {!selected && query.length >= 3 && <button type="button" disabled={busy} onClick={() => setAddressRevision(v => v + 1)}>Обновить подсказки</button>}
    </> : <>
      <label>ИНН юридического лица<input inputMode="numeric" maxLength={10} value={inn} onChange={e => {++generation.current; setBusy(false); setInn(e.target.value); setOrgs([]); setOrganization(''); setConfirmed(false);}}/></label>
      <button type="button" disabled={busy || !/^\d{10}$/.test(inn)} onClick={() => void searchOrganization()}>Найти организацию</button>
      {orgs.length > 0 && <label>Организация и филиал<select value={organization} onChange={e => {setOrganization(e.target.value); setConfirmed(false);}}><option value="">Выберите организацию</option>{orgs.map(row => <option key={row.id} value={row.id}>{row.name} · КПП {row.kpp}</option>)}</select></label>}
      {orgs.filter(row => row.id === organization).map(row => <dl key={row.id}><dt>Название</dt><dd>{row.name}</dd><dt>ИНН / КПП / ОГРН</dt><dd>{row.inn} / {row.kpp} / {row.ogrn}</dd><dt>Юридический адрес</dt><dd>{row.legal_address}</dd></dl>)}
      <label className="contract-check"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>Подтверждаю реквизиты и полномочия представителя</label>
      <p>DaData предоставляет реквизиты. Сервис не подтверждает личность и полномочия представителя.</p>
    </>}
    {busy && <p role="status">Загрузка подсказок…</p>}{error && <p className="feedback error" role="alert">{error}</p>}
  </fieldset>;
}
