"""Pre-issue observations and atomic replacement; no issuance or Rental writes."""

from collections import Counter

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.permissions import require_physical_access
from apps.accounts.models import Account
from apps.catalog.models import ProductComponent
from apps.inventory.models import ProductItem
from apps.inventory.services import current_location
from apps.reservations.models import Reservation, ReservationItemAssignment
from apps.reservations.services import (
    ReservationConflict, _set_item_status, available_items, is_reservation_active,
)
from .models import Inspection, InspectionProblem

INSPECT_PERMISSIONS = ("rentals.add_inspection",)
REPLACE_PERMISSIONS = INSPECT_PERMISSIONS + (
    "rentals.add_inspectionproblem", "reservations.change_reservation",
    "reservations.add_reservationitemassignment",
)


def _positive_id(value, field):
    if type(value) is not int or not 1 <= value <= (1 << 63) - 1:
        raise ValidationError({field: "Укажите положительный BIGINT ID."})


def _text(value, field, limit=None):
    if not isinstance(value, str) or not value.strip() or (limit and len(value) > limit):
        raise ValidationError({field: "Укажите непустой текст допустимой длины."})


def _normalize_observation(condition_ok, completeness_ok, comment, problems):
    if type(condition_ok) is not bool or type(completeness_ok) is not bool:
        raise ValidationError("Результаты осмотра должны быть boolean.")
    if comment is not None and not isinstance(comment, str):
        raise ValidationError({"comment": "Ожидается текст или null."})
    if not isinstance(problems, list):
        raise ValidationError({"problems": "Ожидается список проблем."})
    missing = Counter()
    normalized = []
    for problem in problems:
        if not isinstance(problem, dict) or set(problem) - {
            "problem_type", "description", "product_component_id", "missing_quantity"
        }:
            raise ValidationError({"problems": "Неверные поля проблемы."})
        kind, description = problem.get("problem_type"), problem.get("description")
        if kind not in InspectionProblem.Type.values:
            raise ValidationError({"problem_type": "Неизвестный тип проблемы."})
        _text(description, "description")
        component_id, quantity = problem.get("product_component_id"), problem.get("missing_quantity")
        if kind == InspectionProblem.Type.MISSING_COMPONENT:
            _positive_id(component_id, "product_component_id")
            _positive_id(quantity, "missing_quantity")
            missing[component_id] += quantity
        elif component_id is not None or quantity is not None:
            raise ValidationError("Компонент/количество допустимы только для некомплектности.")
        normalized.append(dict(problem_type=kind, description=description,
                               product_component_id=component_id, missing_quantity=quantity))
    condition = not any(p["problem_type"] != "missing_component" for p in normalized)
    complete = not missing
    if condition_ok != condition or completeness_ok != complete:
        raise ValidationError("Флаги осмотра не соответствуют списку проблем.")
    return normalized, missing


def _validate_missing_components(product_id, missing):
    if not missing:
        return
    components = dict(ProductComponent.objects.filter(
        product_id=product_id, pk__in=missing
    ).values_list("pk", "quantity"))
    if any(pk not in components or amount > components[pk] for pk, amount in missing.items()):
        raise ValidationError({"missing_quantity": "Компонент чужой либо превышено количество комплектации."})


def _observation(product_id, condition_ok, completeness_ok, comment, problems):
    normalized, missing = _normalize_observation(condition_ok, completeness_ok, comment, problems)
    _validate_missing_components(product_id, missing)
    return normalized


def _booking(actor_id, reservation_id, expected_assignment_id, permissions):
    reservation = Reservation.objects.select_for_update().get(pk=reservation_id)
    actor = Account.objects.get(pk=actor_id)
    employee = require_physical_access(actor, reservation.pickup_point_id, permissions)
    assignment = reservation.assignments.order_by("-sequence_no").first()
    if (not assignment or assignment.pk != expected_assignment_id
            or assignment.product_item_id != reservation.assigned_product_item_id):
        raise ReservationConflict("Назначение изменилось. Обновите бронь.")
    return employee, reservation, assignment


def _active_item(reservation, assignment):
    item = ProductItem.objects.select_for_update().get(pk=assignment.product_item_id)
    current_location(item)
    now = timezone.now()
    if (not is_reservation_active(reservation, at=now) or assignment.released_at
            or assignment.assigned_at > now or item.status != "reserved"
            or item.pickup_point_id != reservation.pickup_point_id
            or item.rentals.filter(status="active").exists()):
        raise ReservationConflict("Истёк срок или экземпляр недоступен.")
    return item


def _existing_inspection(reservation, item):
    return reservation.inspections.filter(product_item=item, inspection_type=Inspection.Type.PRE_ISSUE).first()


def _save_observation(inspection, problems):
    inspection.save(force_insert=True)
    for fields in problems:
        InspectionProblem.objects.create(inspection=inspection, **fields)
    return inspection


def _insert_observation(reservation, employee, old, now, condition_ok, completeness_ok, comment, problems):
    inspection = Inspection(product_item=old, employee=employee,
                            inspection_type=Inspection.Type.PRE_ISSUE,
                            reservation=reservation, condition_ok=condition_ok,
                            completeness_ok=completeness_ok, comment=comment, inspected_at=now)
    return _save_observation(inspection, problems)


@transaction.atomic
def record_pre_issue(*, actor_account_id, reservation_id, expected_assignment_id,
                     condition_ok, completeness_ok, comment=None, problems=None):
    employee, reservation, assignment = _booking(
        actor_account_id, reservation_id, expected_assignment_id, INSPECT_PERMISSIONS)
    item = _active_item(reservation, assignment)
    if condition_ok is not True or completeness_ok is not True or problems:
        raise ValidationError("Для проблемного осмотра требуется решение о замене.")
    inspection = _existing_inspection(reservation, item)
    if inspection:
        if inspection.employee_id != employee.pk or inspection.comment != comment:
            raise ReservationConflict("Осмотр уже сохранён с другими данными.")
    else:
        inspection = _insert_observation(reservation, employee, item, timezone.now(), True, True, comment, [])
    return inspection, reservation, assignment


@transaction.atomic
def replace_after_inspection(*, actor_account_id, reservation_id, expected_assignment_id,
                             condition_ok, completeness_ok, reason, comment=None, problems=None,
                             replacement_item_id=None, decline_replacement=False, completion_reason=None):
    _text(reason, "reason", 30)
    employee, reservation, assignment = _booking(
        actor_account_id, reservation_id, expected_assignment_id, REPLACE_PERMISSIONS)
    old = _active_item(reservation, assignment)
    if _existing_inspection(reservation, old):
        raise ReservationConflict("Осмотр уже зафиксирован.")
    normalized = _observation(old.product_id, condition_ok, completeness_ok, comment, problems or [])
    if not normalized or (decline_replacement and replacement_item_id):
        raise ValidationError("Проверьте проблемы и решение о замене.")

    new = None
    if not decline_replacement:
        used = reservation.assignments.values("product_item_id")
        candidates = available_items(old.product_id, reservation.pickup_point_id).exclude(pk__in=used)
        if replacement_item_id:
            candidates = candidates.filter(pk=replacement_item_id)
        new = candidates.select_for_update().first()
        if new:
            current_location(new)
        elif replacement_item_id:
            raise ReservationConflict("Выбранный экземпляр недоступен.")
    if not new:
        _text(completion_reason, "completion_reason", 50)
    now = timezone.now()
    if not is_reservation_active(reservation, at=now):
        raise ReservationConflict("Срок брони истёк.")
    inspection = _insert_observation(reservation, employee, old, now,
                                     condition_ok, completeness_ok, comment, normalized)
    _set_item_status(old, ProductItem.Status.UNAVAILABLE, now, reason=reason)
    assignment.released_at = now
    assignment.save(update_fields=("released_at",))
    if new is not None:
        next_assignment = ReservationItemAssignment(reservation=reservation,
            product_item=new, sequence_no=assignment.sequence_no + 1,
            assigned_by_employee=employee, reason=reason, assigned_at=now)
        next_assignment.save(force_insert=True)
        _set_item_status(new, ProductItem.Status.RESERVED, now)
        reservation.assigned_product_item_id = new.pk
        reservation.save(update_fields=("assigned_product_item",))
        return inspection, reservation, next_assignment
    reservation.status = Reservation.Status.CANCELLED
    reservation.completion_reason = completion_reason
    reservation.cancelled_at = reservation.completed_at = now
    reservation.save(update_fields=(
        "status", "completion_reason", "cancelled_at", "completed_at"))
    return inspection, reservation, assignment
