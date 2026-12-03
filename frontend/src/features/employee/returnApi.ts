import {api, ApiError} from '../../shared/api/client';
import {readEmployeeContract} from './ContractNotice';
import type {EmployeeContract} from './ContractNotice';

export type ReturnProblemType = 'damage' | 'malfunction' | 'missing_component' | 'other';
export type ReturnProblem = {
  problem_type: ReturnProblemType;
  description: string;
  product_component_id?: number;
  missing_quantity?: number;
};
export type ReturnInput = {
  condition_ok: boolean;
  completeness_ok: boolean;
  comment: string | null;
  problems: ReturnProblem[];
};
export type RentalSummary = EmployeeContract & {
  id: string;
  product_item_id: number;
  product_name: string;
  pickup_point_id: number;
  status: 'active' | 'completed';
  started_at: string;
};
export type ReturnResult = {
  id: string;
  product_item_id: number;
  status: 'completed';
  ended_at: string;
  final_amount: string;
  item_status: 'available' | 'unavailable';
  inspection: ReturnInput & {id: number; inspected_at: string};
};
export type RentalForReturn = RentalSummary & {
  ended_at: string | null;
  final_amount: string | null;
  components: {id: number; name: string; quantity: number}[];
  return_result: ReturnResult | null;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function isDate(value: unknown): value is string {
  return typeof value === 'string' && Number.isFinite(Date.parse(value));
}

function isAmount(value: unknown): value is string {
  return typeof value === 'string' && /^\d+(?:\.\d+)?$/.test(value);
}

function invalidResponse(): never {
  throw new ApiError('invalid_return_response', 'Не удалось прочитать данные аренды. Обновите данные.');
}

function readSummary(value: unknown): RentalSummary {
  if (!isRecord(value) || typeof value.id !== 'string' || !isId(value.product_item_id)
    || typeof value.product_name !== 'string' || !isId(value.pickup_point_id)
    || !['active', 'completed'].includes(String(value.status)) || !isDate(value.started_at)) invalidResponse();
  return {
    ...readEmployeeContract(value), id: value.id, product_item_id: value.product_item_id, product_name: value.product_name,
    pickup_point_id: value.pickup_point_id, status: value.status as RentalSummary['status'], started_at: value.started_at,
  };
}

function readResult(value: unknown, rentalId: string): ReturnResult {
  if (!isRecord(value) || value.id !== rentalId || value.status !== 'completed'
    || !isId(value.product_item_id) || !isDate(value.ended_at) || !isAmount(value.final_amount)
    || !['available', 'unavailable'].includes(String(value.item_status)) || !isRecord(value.inspection)) invalidResponse();
  const inspection = value.inspection;
  if (!isId(inspection.id) || !isDate(inspection.inspected_at)
    || typeof inspection.condition_ok !== 'boolean' || typeof inspection.completeness_ok !== 'boolean'
    || !(inspection.comment === null || typeof inspection.comment === 'string') || !Array.isArray(inspection.problems)) invalidResponse();
  const problems = inspection.problems.map(problem => {
    if (!isRecord(problem) || !['damage', 'malfunction', 'missing_component', 'other'].includes(String(problem.problem_type))
      || typeof problem.description !== 'string') invalidResponse();
    const result: ReturnProblem = {problem_type: problem.problem_type as ReturnProblemType, description: problem.description};
    if (problem.problem_type === 'missing_component') {
      if (!isId(problem.product_component_id) || !isId(problem.missing_quantity)) invalidResponse();
      result.product_component_id = problem.product_component_id;
      result.missing_quantity = problem.missing_quantity;
    }
    return result;
  });
  return {
    id: rentalId, product_item_id: value.product_item_id, status: 'completed', ended_at: value.ended_at,
    final_amount: value.final_amount, item_status: value.item_status as ReturnResult['item_status'],
    inspection: {id: inspection.id, inspected_at: inspection.inspected_at,
      condition_ok: inspection.condition_ok, completeness_ok: inspection.completeness_ok,
      comment: inspection.comment, problems},
  };
}

// Защищённые read-only GET: собственный ПВ и сохранённый результат возврата.
export async function getActiveRentals(): Promise<RentalSummary[]> {
  const data = await api<unknown>('/api/employee/rentals/');
  if (!Array.isArray(data)) invalidResponse();
  const rows = data.map(readSummary);
  if (rows.some(row => row.status !== 'active') || new Set(rows.map(row => row.id)).size !== rows.length) invalidResponse();
  return rows;
}

export async function getRentalForReturn(rentalId: string): Promise<RentalForReturn> {
  const data = await api<unknown>(`/api/employee/rentals/${encodeURIComponent(rentalId)}/`);
  const rental = readSummary(data);
  if (!isRecord(data) || rental.id !== rentalId || !Array.isArray(data.components)
    || !(data.ended_at === null || isDate(data.ended_at))
    || !(data.final_amount === null || isAmount(data.final_amount))) invalidResponse();
  const components = data.components.map(component => {
    if (!isRecord(component) || !isId(component.id) || typeof component.name !== 'string' || !isId(component.quantity)) invalidResponse();
    return {id: component.id, name: component.name, quantity: component.quantity};
  });
  if (new Set(components.map(component => component.id)).size !== components.length) invalidResponse();
  const result = data.return_result === null ? null : readResult(data.return_result, rentalId);
  if (rental.status === 'completed') {
    if (!result || result.product_item_id !== rental.product_item_id || result.ended_at !== data.ended_at || result.final_amount !== data.final_amount) invalidResponse();
  } else if (result !== null || data.ended_at !== null || data.final_amount !== null) invalidResponse();
  return {...rental, ended_at: data.ended_at, final_amount: data.final_amount, components, return_result: result};
}

export async function submitReturn(rentalId: string, input: ReturnInput): Promise<ReturnResult> {
  const data = await api<unknown>(`/api/employee/rentals/${encodeURIComponent(rentalId)}/return/`, 'POST', input);
  return readResult(data, rentalId);
}

export function returnError(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Не удалось выполнить запрос. Обновите данные.';
  switch (error.status) {
    case 400: return `Проверьте поля осмотра и количества комплектующих. ${error.message}`;
    case 401:
    case 403: return 'Доступ запрещён. Проверьте вход, права сотрудника своего пункта выдачи и обновите страницу.';
    case 404: return 'Аренда не найдена или недоступна в вашем пункте выдачи.';
    case 409: return `Состояние аренды изменилось. Обновите данные перед следующим действием. ${error.message}`;
    default: return 'Подтверждение сервера не получено. Проверьте соединение и обновите данные.';
  }
}
