import {api} from '../../shared/api/client';
import type {Category, Product} from './types';

export const getCategories = () => api<Category[]>('/api/categories/');

export function getProducts(search: string, category: string) {
  const query = new URLSearchParams();
  if (search) query.set('search', search);
  if (category) query.set('category', category);
  const params = query.toString();
  return api<Product[]>(`/api/products/${params ? `?${params}` : ''}`);
}
