"""Canonical definitions for the implemented count metrics, not a universal ontology."""

from typing import Literal

from pydantic import BaseModel

MetricCode = Literal[
    "population",
    "households",
    "housing_units",
    "migration_inflow",
    "migration_outflow",
]
Unit = Literal["persons", "households", "housing_units"]


class MetricDefinition(BaseModel):
    code: MetricCode
    label: str
    unit: Unit
    source_variable: str
    universe: str
    source_id: str = "census_acs5"
    aggregation: Literal["sum_disjoint_same_period"] = "sum_disjoint_same_period"
    limitation: str = "ACS five-year survey estimate; overlapping periods are not independent."


METRICS = {
    "population": MetricDefinition(
        code="population",
        label="Population",
        unit="persons",
        source_variable="B01003_001",
        universe="Total population",
    ),
    "households": MetricDefinition(
        code="households",
        label="Households",
        unit="households",
        source_variable="B11001_001",
        universe="Households",
    ),
    "housing_units": MetricDefinition(
        code="housing_units",
        label="Housing units",
        unit="housing_units",
        source_variable="B25001_001",
        universe="Housing units",
    ),
    "migration_inflow": MetricDefinition(
        code="migration_inflow",
        label="County migration inflow (individuals)",
        unit="persons",
        source_variable="n2",
        universe="County-level tax return individuals moving into county",
        source_id="irs_soi",
        limitation="IRS SOI county-to-county migration data; suppressed below threshold and excludes non-filers.",
    ),
    "migration_outflow": MetricDefinition(
        code="migration_outflow",
        label="County migration outflow (individuals)",
        unit="persons",
        source_variable="n2",
        universe="County-level tax return individuals moving out of county",
        source_id="irs_soi",
        limitation="IRS SOI county-to-county migration data; suppressed below threshold and excludes non-filers.",
    ),
}
