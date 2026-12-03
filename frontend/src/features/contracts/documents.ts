import {api, ApiError} from '../../shared/api/client';
import {date, invalid, record, uuid} from './api';
export const documentLabels: Record<string, string> = {contract: 'Договор аренды', initial_receipt: 'Квитанция первоначальной оплаты', extension_agreement: 'Соглашение о продлении', extension_receipt: 'Квитанция оплаты продления'};
export type Document = {id: string; type: string; number: string; created_at: string; download_url: string};
export type DocumentList = {documents: Document[]; pending_types: string[]};
export async function getDocuments(contract: string): Promise<DocumentList> {
  if (!uuid(contract)) invalid();
  const v = await api<unknown>(`/api/contracts/${contract}/documents/`);
  if (!record(v) || !Array.isArray(v.documents) || !Array.isArray(v.pending_types) || !v.pending_types.every(k => typeof k === 'string' && k in documentLabels)) invalid();
  for (const row of v.documents) if (!record(row) || !uuid(row.id) || typeof row.type !== 'string' || !(row.type in documentLabels)
    || typeof row.number !== 'string' || !date(row.created_at) || row.download_url !== `/api/documents/${row.id}/download/`) invalid();
  return {documents: v.documents.map(row => ({id: row.id, type: row.type, number: row.number, created_at: row.created_at, download_url: row.download_url})), pending_types: v.pending_types};
}
export async function downloadDocument(document: Document, stillActive: () => boolean) {
  if (!uuid(document.id) || document.download_url !== `/api/documents/${document.id}/download/`) invalid();
  let response: Response;
  try {response = await fetch(document.download_url, {credentials: 'same-origin', redirect: 'error', headers: {Accept: 'application/pdf'}, cache: 'no-store'});}
  catch {throw new ApiError('network_error', 'Не удалось скачать документ.');}
  if (response.status === 401) window.dispatchEvent(new Event('beri:session-expired'));
  if (!response.ok) throw new ApiError('download_failed', 'Документ недоступен. Обновите список.', {}, response.status);
  if (response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase() !== 'application/pdf') invalid();
  const blob = await response.blob();
  if (!stillActive()) return;
  const url = URL.createObjectURL(blob);
  const anchor = window.document.createElement('a');
  anchor.href = url; anchor.download = `${document.type}-${document.id}.pdf`; anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
