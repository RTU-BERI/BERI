import {api, ApiError} from '../../shared/api/client';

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
export type RentalSummary = {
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
