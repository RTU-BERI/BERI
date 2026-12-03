import {invalid, labels, moscowTime, record, uuid, date} from '../contracts/api';

export type EmployeeContract = {contract_id: string | null; contract_status: string | null; contract_current_end_at: string | null; contract_can_issue: boolean | null; contract_requires_attention: boolean | null};
export function readEmployeeContract(value: unknown): EmployeeContract {
  if (!record(value)) invalid();
  const keys = ['contract_id', 'contract_status', 'contract_current_end_at', 'contract_can_issue', 'contract_requires_attention'];
  // Missing/null additions are legacy responses. A linked contract must carry all flags.
  if (keys.every(k => value[k] == null)) return {contract_id: null, contract_status: null, contract_current_end_at: null, contract_can_issue: null, contract_requires_attention: null};
  if (!uuid(value.contract_id) || typeof value.contract_status !== 'string' || !date(value.contract_current_end_at)
    || typeof value.contract_can_issue !== 'boolean' || typeof value.contract_requires_attention !== 'boolean') invalid();
  return Object.fromEntries(keys.map(k => [k, value[k]])) as EmployeeContract;
}
export function ContractNotice({value, issuance = false}: {value: EmployeeContract; issuance?: boolean}) {
  if (!value.contract_id) return null;
  return <div className="feedback"><p>Договор: {labels[value.contract_status ?? ''] ?? value.contract_status} · Окончание: {moscowTime(value.contract_current_end_at!)}</p>
    {value.contract_requires_attention && <p>Требуется внимание сотрудника.</p>}
    {issuance && !value.contract_can_issue && <p role="status">Выдача по текущему состоянию договора недоступна. Обновите данные. Причину уточните у ответственного сотрудника.</p>}
    {!issuance && <p>Возврат по договору завершает аренду без повторного списания. При ожидающем продлении сервер может временно отклонить возврат; проверьте состояние и обновите данные.</p>}
  </div>;
}
