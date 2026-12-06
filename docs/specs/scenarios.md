# Scenarios (Task 10): mortgage payment and cost burden

Status: implemented as arithmetic sensitivity, proposed for owner review. Not a forecast.

## Contract

- **Route.** `GET /api/v1/scenarios/mortgage`.
- **Required inputs.**
  - `rate_pct`, from 0 to 30. No rate is ever assumed or defaulted: the engine ingests no rate series.
  - A `price`, or a geography (`geo_type` and `geo_id`) to seed it.
- **Optional inputs.**
  - `down_payment_pct`, default 20.
  - `term_years`, from 1 to 40, default 30.
  - `income`, `tax_rate_pct`, `insurance_annual` and `hoa_monthly`.
  - `as_of` and `snapshot_id`.
- **Seeding.**
  - With a geography, a missing price or income comes from the ACS median home value and median household income.
  - Both values come from one release and one geography vintage: the latest period, the current vintage first, and ACS 1-year on ties.
  - `as_of` applies to the seed, so the scenario replays what was public on that date.
- **Outputs.**
  - The loan amount.
  - The monthly principal and interest, plus each supplied cost and the total.
  - The share of gross income, against the HUD 30% cost-burden line.
  - The price at a 30% burden.
  - A sensitivity grid at the rate ±1 and ±2 points (floored at 0) and the price ±10%.
  - Excluded costs, listed explicitly.
  - With seeded medians, the burden at their 90% margin-of-error endpoints, labeled as input uncertainty and not a confidence interval.
  - The result is labeled `observation_type: scenario_arithmetic`.

## Formulas

- **Payment.** Payment = L·r / (1 − (1 + r)^−n), with r = rate / 1200 and n = 12 × term. A zero rate gives L / n.
- **Burden.** Burden = 100 × 12 × included monthly costs / income. It is null when no income is given or the income is zero, never infinite.
- **Price at burden b.** Price = (b × income / 1200 − insurance / 12 − HOA) / (payment per dollar × (1 − down) + tax / 1200). The result is floored at 0.

## Exclusions and claims

- **Always excluded:** mortgage insurance, maintenance, utilities and closing costs.
- **Excluded unless supplied:** property tax, insurance and HOA.
- **No claims.** The route makes no causal or predictive claim and says nothing about any household's eligibility.
- **Seed caveats.**
  - The ACS median home value is an owner's estimate, not a sale price.
  - The ACS median household income includes renters.

## Tests

`backend/tests/test_scenarios.py` covers:
- known payments and the zero-rate case L/360;
- invalid inputs: negative values, NaN, infinity, out-of-range rates and fractional terms;
- the exclusions list;
- the round trip of the threshold price;
- monotonicity of the sensitivity grid;
- seeding from one release, and point-in-time seeding;
- user-only inputs and error codes.

`frontend/tests/e2e/journey.spec.ts` runs the scenario journey on real data.
