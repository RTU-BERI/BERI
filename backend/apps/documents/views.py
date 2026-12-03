from django.db import DatabaseError
from django.http import FileResponse
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.permissions import IsClient
from . import services
from .errors import DocumentError

ERRORS = {
    "permission_denied": (403, "Доступ запрещён."),
    "not_found": (404, "Запрошенный объект не найден."),
    "file_unavailable": (503, "Документ временно недоступен. Повторите попытку позднее."),
    "upstream_unavailable": (503, "Сервис документов временно недоступен."),
    "invalid_input": (400, "Проверьте переданные данные."),
    "method_not_allowed": (405, "Метод не поддерживается."),
}


class DocumentView(APIView):
    authentication_classes = (SessionAuthentication,)
    permission_classes = (IsClient,)

    def handle_exception(self, exc):
        if isinstance(exc, DocumentError):
            code = exc.code if exc.code in ERRORS else "upstream_unavailable"
            status, detail = ERRORS[code]
            return Response({"code": code, "detail": detail}, status=status)
        if isinstance(exc, DatabaseError):
            return self.handle_exception(DocumentError("upstream_unavailable"))
        response = super().handle_exception(exc)
        code = {403: "permission_denied", 404: "not_found", 405: "method_not_allowed"}.get(response.status_code, "invalid_input")
        response.data = {"code": code, "detail": ERRORS[code][1]}
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ContractDocumentListView(DocumentView):
    def get(self, request, pk):
        return Response(services.list_contract_documents(customer_id=request.user.pk, contract_id=pk))


class DocumentDownloadView(DocumentView):
    def get(self, request, pk):
        document, stream = services.get_document_for_download(customer_id=request.user.pk, document_id=pk)
        return FileResponse(stream, as_attachment=True, filename=f"{document['number']}.pdf", content_type="application/pdf")
