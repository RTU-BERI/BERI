import {api} from '../../shared/api/client';
import type {PickupPoint, ProductAvailability, ProductDetail} from './types';

export const getProduct = (id: number) => api<ProductDetail>(`/api/products/${id}/`);
export const getPickupPoints = () => api<PickupPoint[]>('/api/pickup-points/');
export const getProductAvailability = (id: number) => api<ProductAvailability>(`/api/products/${id}/availability/`);
