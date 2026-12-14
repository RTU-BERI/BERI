import {api} from '../../shared/api/client';
import {useLoad} from '../../shared/useLoad';

export type Category = {id: number; name: string};
export type Product = {
  id: number; name: string; category: number; status: string;
  image_url: string | null; brand: string | null; model: string | null;
};
export type ProductDetail = Omit<Product, 'category'> & {
  description: string | null; category: Category;
  attributes: {name: string; unit: string | null; value_text: string | null;
    value_number: string | null; value_boolean: boolean | null}[];
  components: {name: string; quantity: number}[];
  tariff: {hourly_rate: string; valid_from: string; valid_to: string | null} | null;
};
export type PickupPoint = {id: number; name: string; address: string; status: string;
  working_hours: {weekday: number; opens_at: string; closes_at: string}[]};
type ProductAvailability = {product_id: number; pickup_points: {pickup_point_id: number; available_count: number}[]};

export const getCategories = () => api<Category[]>('/api/categories/');

export function getProducts(search: string, category: string) {
  const query = new URLSearchParams();
  if (search) query.set('search', search);
  if (category) query.set('category', category);
  const params = query.toString();
  return api<Product[]>(`/api/products/${params ? `?${params}` : ''}`);
}

export const getProduct = (id: number) => api<ProductDetail>(`/api/products/${id}/`);
export const getPickupPoints = () => api<PickupPoint[]>('/api/pickup-points/');
export const getProductAvailability = (id: number) => api<ProductAvailability>(`/api/products/${id}/availability/`);


// Карточки истории доступны даже при ошибке чтения одного из справочников.
export function useReferences() {
  const products = useLoad(() => getProducts('', ''), () => 'Товары недоступны');
  const points = useLoad(getPickupPoints, () => 'Пункты выдачи недоступны');
  return {
    products: new Map(products.data?.map(row => [row.id, row])),
    points: new Map(points.data?.map(row => [row.id, row])),
  };
}
