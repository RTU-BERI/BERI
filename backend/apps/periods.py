from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import models


def period_constraints(owner, prefix):
    """Один полуоткрытый интервал [valid_from, valid_to) на момент времени."""
    period = models.Func(models.F("valid_from"), models.F("valid_to"), RangeBoundary(),
                         function="TSTZRANGE", output_field=DateTimeRangeField())
    return [
        models.CheckConstraint(
            condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gt=models.F("valid_from")),
            name=prefix + "_valid_period",
        ),
        ExclusionConstraint(
            name=prefix + "_no_overlap",
            expressions=[(owner, RangeOperators.EQUAL), (period, RangeOperators.OVERLAPS)],
        ),
    ]
