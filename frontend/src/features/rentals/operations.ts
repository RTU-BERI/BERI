type Operation = {key: string; outcome: 'sending' | 'unknown' | 'pending' | 'succeeded' | 'failed'};
const operations = new Map<string, Operation>();
export const clearDebtOperations = () => operations.clear();
export const getDebtOperation = (account: string, debt: string) => operations.get(`${account}/${debt}`);
export function beginDebtOperation(account: string, debt: string): Operation | null {
  const previous = getDebtOperation(account, debt);
  if (previous?.outcome === 'sending' || previous?.outcome === 'pending' || previous?.outcome === 'succeeded') return null;
  // A transport failure is never proof of a declined payment: reuse the exact key.
  const operation: Operation = {key: previous?.outcome === 'unknown' ? previous.key : `debt:${crypto.randomUUID()}`, outcome: 'sending'};
  operations.set(`${account}/${debt}`, operation);
  return operation;
}
export function finishDebtOperation(account: string, debt: string, operation: Operation, outcome: Operation['outcome']) {
  if (getDebtOperation(account, debt) === operation) operation.outcome = outcome;
}
