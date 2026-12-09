# Calculators (`/api/v1/calculators/*`)

**Status:** implemented 2026-12-06 (third pass). **Code:** `backend/app/analytics/calculators.py` (pure functions),
routes in `backend/app/api/scenarios.py`. **Tests:** `backend/tests/test_calculators.py`. The mortgage scenario
(`/scenarios/mortgage`, [scenarios.md](scenarios.md)) is unchanged.

**Principle.** Assumptions belong to the user and data belongs to the engine; the calculators keep them apart.
Every input is echoed in `assumptions`. No appreciation, rent growth, investment return, rate or cost is defaulted
or read from data, and no property-specific value is filled in. Optional costs default to 0 and are visible as 0.
The calculators read no snapshot, so they answer even before a build.

| Route | Required | Optional | Returns |
|---|---|---|---|
| `GET /calculators/rent-vs-buy` | `price`, `monthly_rent`, `rate_pct`, `appreciation_pct`, `rent_growth_pct`, `investment_return_pct`, `horizon_years` | `down_payment_pct` (20), `term_years` (30), `property_tax_rate_pct`, `insurance_annual`, `maintenance_pct`, `hoa_monthly`, `buy_closing_pct`, `sell_cost_pct` | Year-by-year home value, loan balance, owner cost, rent, both net worths, and `break_even_year` (first year buying is ahead, or null) |
| `GET /calculators/seller-proceeds` | `sale_price` | `loan_payoff`, `commission_pct`, `closing_costs`, `transfer_tax_pct`, `concessions`, `other_liens` | Each deduction, the total and the net proceeds before income tax |

**Rent-versus-buy method.** Annual steps. Owner costs are principal and interest (until the term ends), property tax
and maintenance on the start-of-year value, insurance and HOA dues. Whichever side spends less in a year invests the
difference at `investment_return_pct`. The renter starts by investing the buyer's down payment and closing costs.
Owner net worth is the value less selling costs, less the loan balance, plus investments. Not modelled (listed in
`excluded`): income tax on gains, deductions, mortgage insurance, renter's insurance and moving costs.

Response: `{kind: "calculator", assumptions, data, notes}` (no snapshot envelope: no data is read).
