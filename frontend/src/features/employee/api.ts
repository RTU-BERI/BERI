import {api, ApiError} from '../../shared/api/client';

export type Reservation = {
  id: string;
  product_id: number;
  pickup_point_id: number;
  assigned_product_item_id: number | null;
  status: string;
  expires_at: string;
};

export type Inspection = {
  id: number;
  product_item_id: number;
  condition_ok: boolean;
  completeness_ok: boolean;
  comment: string | null;
  inspected_at: string;
  problems: {problem_type: string; description: string}[];
};

export type InspectionHistory = {
  reservation_id: string;
  reservation_status: string;
  assigned_product_item_id: number | null;
  expected_assignment_id: number | null;
  expires_at: string;
  inspections: Inspection[];
};

export type Rental = {id: string; status: string; started_at: string};
export type ProblemType = 'damage' | 'malfunction' | 'other';
export type ReplacementInput = {
  expected_assignment_id: number;
  condition_ok: false;
  completeness_ok: true;
  comment: string | null;
  problems: {problem_type: ProblemType; description: string}[];
  reason: string;
  completion_reason?: string;
};

function reservationPath(reservationId: string) {
  return `/api/employee/reservations/${encodeURIComponent(reservationId)}/`;
}

export async function getEmployeeReservations(): Promise<Reservation[]> {
  const rows = await api<Reservation[]>('/api/employee/reservations/');
  return rows.map(({id, product_id, pickup_point_id, assigned_product_item_id, status, expires_at}) =>
    ({id, product_id, pickup_point_id, assigned_product_item_id, status, expires_at}));
}

export async function getInspections(reservationId: string): Promise<InspectionHistory> {
  const data = await api<InspectionHistory>(`${reservationPath(reservationId)}inspections/`);
  if (data?.reservation_id !== reservationId || !Array.isArray(data.inspections)) {
    throw new ApiError('invalid_response', 'Не удалось прочитать историю осмотров.');
  }
  return data;
}

export function recordHealthyInspection(reservationId: string, assignmentId: number, comment: string) {
  return api(`${reservationPath(reservationId)}inspections/`, 'POST', {
    expected_assignment_id: assignmentId, condition_ok: true, completeness_ok: true,
    comment: comment || null, problems: [],
  });
}

export function replaceItem(reservationId: string, input: ReplacementInput) {
  // replacement_item_id пропущен: подходящий экземпляр подбирает Django.
  return api(`${reservationPath(reservationId)}replace/`, 'POST', input);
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
  if (!(error instanceof ApiError)) return 'Не удалось выполнить запрос. Обновите данные.';
  switch (error.status) {
    case 400:
      return 'Сервер отклонил данные. Проверьте описание, причину и согласие на отмену при отсутствии замены.';
    case 401:
    case 403:
      return 'Доступ запрещён или сессия завершилась. Войдите под учётной записью сотрудника с правами своего пункта выдачи. Если вход выполнен, обновите страницу для проверки сессии и CSRF.';
    case 404:
      return 'Бронирование не найдено или недоступно в вашем пункте выдачи.';
    case 409:
      return 'Состояние изменилось или условия операции не выполнены. Возможны истечение брони, другое назначение или ограничения выдачи. Обновите данные.';
    default:
      return 'Не удалось получить подтверждение сервера. Проверьте соединение и обновите данные.';
  }
}

export function statusName(status: string) {
  return ({active: 'Действует', fulfilled: 'Выдано', cancelled: 'Отменено', expired: 'Истекло'} as Record<string, string>)[status] ?? status;
}

export function displayTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Дата недоступна' : date.toLocaleString('ru-RU');
}
