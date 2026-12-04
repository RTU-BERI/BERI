export type PaymentStatus = 'pending' | 'succeeded' | 'failed';

export type Debt = {
  id: string;
  rental_id: string;
  amount: string;
  status: 'open' | 'paid';
  created_at: string;
  settled_at: string | null;
  payment_status: PaymentStatus | null;
};

export type RentalPayment = {id: string; amount: string; status: PaymentStatus; created_at: string; resolved_at: string | null};
export type Rental = {
  contract_id?: string | null;
  id: string; reservation_id: string; product_id: number; pickup_point_id: number;
  status: 'active' | 'completed'; started_at: string; ended_at: string | null;
  hourly_rate_applied: string; final_amount: string | null; payments: RentalPayment[]; debt: Debt | null;
};
export type Settlement = {debt: Debt; payment: RentalPayment};
