"""Provider-independent parcel and transaction records (docs/nationwide/parcels-transactions.md).

No source is integrated: no nationwide parcel or deed dataset is available at $0 under terms that allow it, and every
candidate is gated in configs/property_sources.yaml. These contracts let a licensed or authorized source be added by
writing one adapter, without changing the statistics.

Rules enforced here:
- Parcel identifiers are jurisdiction-scoped: the key is (state FIPS, county FIPS, jurisdiction, parcel id). A parcel
  id is never assumed unique across counties, and is kept as text (leading zeros, dashes).
- Owner names, mailing addresses, buyer/seller names and contact details are refused at the record boundary: a
  source column that carries them is dropped by the adapter and must never reach a record (FORBIDDEN_FIELDS).
- Assessed or estimated values are separate fields and can never fill a sale price.
"""
from dataclasses import dataclass, field
from datetime import date

FORBIDDEN_FIELDS = frozenset({
    "owner", "owner_name", "owner1", "owner2", "grantor", "grantee", "buyer", "buyer_name", "seller", "seller_name",
    "mail_address", "mailing_address", "owner_address", "phone", "email", "taxpayer", "taxpayer_name",
})


class PrivacyError(ValueError):
    pass


def refuse_personal_fields(columns) -> None:
    bad = sorted({c.lower() for c in columns} & FORBIDDEN_FIELDS)
    if bad:
        raise PrivacyError(f"personal fields must be dropped by the adapter before records are built: {bad}")


def _fips(s: str, width: int, what: str) -> str:
    if not (isinstance(s, str) and s.isdigit() and len(s) == width):
        raise ValueError(f"{what} must be a {width}-digit string with leading zeros, got {s!r}")
    return s


@dataclass(frozen=True)
class ParcelKey:
    state_fips: str
    county_fips: str  # 5 digits, includes the state
    jurisdiction: str  # assessing body, e.g. "county" or a township code where townships assess
    parcel_id: str  # as published, text

    def __post_init__(self):
        _fips(self.state_fips, 2, "state_fips")
        _fips(self.county_fips, 5, "county_fips")
        if not self.county_fips.startswith(self.state_fips):
            raise ValueError("county_fips must begin with state_fips")
        if not self.parcel_id.strip():
            raise ValueError("empty parcel id")

    @property
    def uid(self) -> str:
        return f"{self.county_fips}:{self.jurisdiction}:{self.parcel_id.strip()}"


@dataclass(frozen=True)
class Licence:
    source_id: str
    terms_url: str
    category: str  # A-E, configs/source_registry.yaml
    redistribution: str
    retrieved_on: date


@dataclass
class ParcelRecord:
    key: ParcelKey
    licence: Licence
    effective_date: date | None
    published_date: date | None
    lat: float | None = None
    lon: float | None = None
    geometry_wkb: bytes | None = None
    land_area_sqft: float | None = None
    property_class: str | None = None  # source code, mapped separately; never guessed
    building_area_sqft: float | None = None
    year_built: int | None = None
    assessed_value: float | None = None  # an assessment, never a price
    assessment_year: int | None = None
    tax_amount: float | None = None
    tax_year: int | None = None
    characteristics: dict = field(default_factory=dict)
    quality_flags: list[str] = field(default_factory=list)


TRANSFER_TYPES = ("arms_length", "non_market", "unknown")


@dataclass
class TransactionRecord:
    transaction_id: str  # source document number, scoped by county
    county_fips: str
    parcel_keys: tuple[ParcelKey, ...]  # several for multi-parcel sales
    transaction_date: date | None
    recorded_date: date | None
    sale_price: float | None  # consideration stated on the deed; None when not disclosed (non-disclosure states)
    property_type: str | None
    licence: Licence
    deed_type: str | None = None
    transfer_type: str = "unknown"  # from the source's own code only
    supersedes: str | None = None  # id of a corrected record this one replaces
    building_area_sqft: float | None = None
    quality_flags: list[str] = field(default_factory=list)

    def __post_init__(self):
        _fips(self.county_fips, 5, "county_fips")
        if self.transfer_type not in TRANSFER_TYPES:
            raise ValueError(f"transfer_type must be one of {TRANSFER_TYPES}")
        if not self.parcel_keys:
            raise ValueError("a transaction needs at least one parcel")
