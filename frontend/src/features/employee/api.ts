import {api, ApiError} from '../../shared/api/client';

import type {Reservation} from '../reservations/types';

type Inspection = {
  id: number; product_item_id: number; inspected_at: string;
  condition_ok: boolean; completeness_ok: boolean; comment: string | null;
  problems: {description: string}[];
};

type InspectionHistory = {
  reservation_id: string; reservation_status: string; expires_at: string;
  assigned_product_item_id: number | null; expected_assignment_id: number | null;
  inspections: Inspection[];
};

export type Rental = {id: string; status: string; started_at: string};
export type ProblemType = 'damage' | 'malfunction' | 'other';

function reservationPath(reservationId: string) {
  return `/api/employee/reservations/${encodeURIComponent(reservationId)}/`;
}

export async function getEmployeeReservations() {
  const rows = await api<Reservation[]>('/api/employee/reservations/');
  return rows.map(({id, product_id, pickup_point_id, status, expires_at}) =>
    ({id, product_id, pickup_point_id, status, expires_at}));
}

export async function getInspections(reservationId: string): Promise<InspectionHistory> {
  const data = await api<InspectionHistory>(`${reservationPath(reservationId)}inspections/`);
  if (data?.reservation_id !== reservationId || !Array.isArray(data.inspections)) {
    throw new ApiError('invalid_response', 'Не удалось прочитать историю осмотров.');
  }
  return data;
}

export function inspect(id: string, assignment: number, comment: string,
                        defect?: {type: ProblemType; description: string; reason: string; decision: 'replace' | 'cancel' | 'decline'}) {
  const path = reservationPath(id) + (defect ? 'replace/' : 'inspections/');
  return api(path, 'POST', {
    expected_assignment_id: assignment, condition_ok: !defect, completeness_ok: true,
    comment: comment || null, reason: defect?.reason,
    decline_replacement: defect?.decision === 'decline' || undefined,
    completion_reason: defect?.decision === 'decline' ? 'Клиент отказался от замены'
      : defect?.decision === 'cancel' ? 'Нет свободной замены' : undefined,
    problems: defect ? [{problem_type: defect.type, description: defect.description}] : [],
  });
}

export async function issueItem(reservationId: string, assignmentId: number): Promise<Rental> {
  const rental = await api<Rental>(`${reservationPath(reservationId)}issue/`, 'POST', {
    expected_assignment_id: assignmentId,
  });
  if (rental?.status !== 'active' || typeof rental.id !== 'string' || !Number.isFinite(Date.parse(rental.started_at))) {
    throw new ApiError('invalid_response', 'Не удалось подтвердить выдачу. Обновите данные.');
  }
  return {id: rental.id, status: rental.status, started_at: rental.started_at};
}

export function employeeError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 400) return 'Проверьте данные осмотра, комплектность и причину замены.';
    if ([401, 403].includes(error.status)) return 'Проверьте вход, права сотрудника и обновите страницу.';
    if (error.status === 404) return 'Запись не найдена или недоступна в вашем пункте выдачи.';
    if (error.status === 409) return error.message;
  }
  return 'Нет подтверждения сервера. Проверьте соединение и обновите данные.';
}

export function statusName(status: string) {
  return ({active: 'Действует', fulfilled: 'Выдано', cancelled: 'Отменено', expired: 'Истекло'} as Record<string, string>)[status] ?? status;
}

export function displayTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Дата недоступна' : date.toLocaleString('ru-RU');
}

export type ReturnProblemType = ProblemType | 'missing_component';
export type ReturnProblem = {
  problem_type: ReturnProblemType; description: string;
  product_component_id?: number; missing_quantity?: number;
};
export type ReturnInput = {
  condition_ok: boolean; completeness_ok: boolean; comment: string | null; problems: ReturnProblem[];
};
type RentalSummary = {
  id: string; product_item_id: number; product_name: string; pickup_point_id: number;
  status: 'active' | 'completed'; started_at: string;
};
export type ReturnResult = {
  id: string; product_item_id: number; status: 'completed'; ended_at: string;
  final_amount: string; item_status: 'available' | 'unavailable';
  inspection: ReturnInput & {id: number; inspected_at: string};
};
export type RentalForReturn = RentalSummary & {
  components: {id: number; name: string; quantity: number}[];
  return_result: ReturnResult | null;
};

function validateResult(result: ReturnResult, rentalId: string) {
  if (result?.id !== rentalId || result.status !== 'completed'
    || !Number.isFinite(Date.parse(result.ended_at)) || typeof result.final_amount !== 'string'
    || !/^\d+\.\d{2}$/.test(result.final_amount)
    || !['available', 'unavailable'].includes(result.item_status) || !result.inspection?.id) {
    throw new ApiError('invalid_return_response', 'Не удалось подтвердить результат возврата.');
  }
  return result;
}

export const getActiveRentals = () => api<RentalSummary[]>('/api/employee/rentals/');

export async function getRentalForReturn(rentalId: string) {
  const data = await api<RentalForReturn>(`/api/employee/rentals/${encodeURIComponent(rentalId)}/`);
  if (data?.id !== rentalId || !Array.isArray(data.components)
    || !['active', 'completed'].includes(data.status)
    || (data.status === 'completed') !== Boolean(data.return_result)) {
    throw new ApiError('invalid_return_response', 'Не удалось прочитать данные аренды.');
  }
  if (data.return_result && validateResult(data.return_result, rentalId).product_item_id !== data.product_item_id) {
    throw new ApiError('invalid_return_response', 'Экземпляр в результате возврата не совпадает с арендой.');
  }
  return data;
}

export async function submitReturn(rentalId: string, input: ReturnInput) {
  const result = await api<ReturnResult>(`/api/employee/rentals/${encodeURIComponent(rentalId)}/return/`, 'POST', input);
  return validateResult(result, rentalId);
}
