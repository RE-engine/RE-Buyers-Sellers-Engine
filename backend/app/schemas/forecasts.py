"""Forecast contracts (forecasts.parquet rows and /api/v1 forecast responses)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, model_validator

ValidationStatus = Literal["insufficient_history", "insufficient_test_origins", "baseline_only", "skill_not_significant", "poor_calibration",
                           "passes_backtest_pending_approval", "passes_retrospective_backtest_pending_approval"]


class ForecastRecord(BaseModel):
    target: str
    metric_code: str
    geo_type: str
    geo_id: str
    geo_vintage: str
    origin_period: datetime  # latest observed period at the origin
    origin_date: datetime | None  # when that information was (first) available
    target_period: datetime
    horizon: int
    horizon_unit: Literal["month", "quarter", "year"]
    months_ahead: float | None  # target period end minus origin date
    model: str
    role: Literal["published", "baseline"]
    point: float  # cumulative growth from the origin level, as a proportion
    lower: float | None
    upper: float | None
    interval_level: float
    unit: str
    origin_level: float
    point_level: float
    lower_level: float | None
    upper_level: float | None
    validation_status: ValidationStatus
    evaluation_id: str
    training_snapshot: str
    flags: str
    forecast_version: str

    @model_validator(mode="after")
    def _ordered(self):
        if self.lower is not None and self.upper is not None and not self.lower <= self.upper:
            raise ValueError("interval bounds out of order")
        if self.target.startswith("property_value") and not (self.months_ahead is not None and self.months_ahead < 12):
            raise ValueError("property-value horizons must be strictly below 12 months")
        return self
