"""Pune-first, India-wide, and International Remote job ranking & Relocation Intelligence."""

from __future__ import annotations

from pydantic import BaseModel, Field

LOCATION_SCORES: dict[str, float] = {
    "pune": 100.0,
    "international_remote_india": 90.0,
    "other_indian_cities": 85.0,
    "international_relocation": 50.0,
}

WEIGHTS: dict[str, float] = {
    "technical_suitability": 0.30,
    "compensation": 0.25,
    "company_and_growth": 0.15,
    "location_preference": 0.15,
    "role_quality": 0.10,
    "work_arrangement": 0.05,
}

# Approximate monthly living cost (INR) for relocation comparison
ESTIMATED_MONTHLY_COL_INR: dict[str, int] = {
    "pune": 45000,
    "bengaluru": 65000,
    "bangalore": 65000,
    "mumbai": 80000,
    "hyderabad": 50000,
    "delhi": 60000,
    "gurgaon": 65000,
    "noida": 55000,
    "remote": 35000,
}


class RelocationAssessment(BaseModel):
    relocation_required: bool
    relocation_support_offered: bool
    estimated_monthly_col_inr: int
    expected_annual_take_home_inr: float
    expected_annual_net_savings_inr: float
    office_attendance: str
    india_remote_eligible: bool
    notes: str


class RankingBreakdown(BaseModel):
    total_score: float = Field(..., ge=0.0, le=100.0)
    location_score: float
    compensation_score: float
    technical_suitability: float
    company_and_growth: float
    role_quality: float
    work_arrangement: float
    relocation: RelocationAssessment


def classify_location_tier(location: str, is_remote: bool = False, india_remote_eligible: bool = False) -> str:
    loc = location.strip().lower()
    if "pune" in loc:
        return "pune"
    if india_remote_eligible or (is_remote and "india" in loc):
        return "international_remote_india"
    if any(city in loc for city in ("india", "bengaluru", "bangalore", "hyderabad", "mumbai", "delhi", "gurgaon", "noida", "chennai")):
        return "other_indian_cities"
    if is_remote:
        return "international_remote_india"
    return "international_relocation"


def evaluate_relocation(
    location: str,
    location_tier: str,
    compensation_lpa: float,
    relocation_support_offered: bool = False,
    office_attendance: str = "hybrid",
) -> RelocationAssessment:
    loc_lower = location.strip().lower()
    relocation_required = location_tier in ("other_indian_cities", "international_relocation") and "pune" not in loc_lower
    india_remote_eligible = location_tier == "international_remote_india" or "remote" in loc_lower

    monthly_col = ESTIMATED_MONTHLY_COL_INR["remote"] if not relocation_required and "remote" in loc_lower else 55000
    for city, col in ESTIMATED_MONTHLY_COL_INR.items():
        if city in loc_lower:
            monthly_col = col
            break

    gross_inr = max(compensation_lpa, 0.0) * 100_000.0
    # Simple conservative effective take-home estimate (~72% after tax/PF)
    take_home_inr = round(gross_inr * 0.72, 2)
    net_savings_inr = round(take_home_inr - (monthly_col * 12), 2)

    notes = (
        "No relocation needed (Pune/Remote)."
        if not relocation_required
        else f"Relocation required to {location or location_tier}; est. COL ₹{monthly_col:,}/mo."
    )
    return RelocationAssessment(
        relocation_required=relocation_required,
        relocation_support_offered=relocation_support_offered,
        estimated_monthly_col_inr=monthly_col,
        expected_annual_take_home_inr=take_home_inr,
        expected_annual_net_savings_inr=net_savings_inr,
        office_attendance=office_attendance,
        india_remote_eligible=india_remote_eligible,
        notes=notes,
    )


def score_opportunity(
    *,
    technical_suitability: float,
    compensation_lpa: float,
    company_and_growth: float,
    location: str,
    location_tier: str | None = None,
    role_quality: float = 75.0,
    work_arrangement: float = 80.0,
    relocation_support_offered: bool = False,
    office_attendance: str = "hybrid",
    target_lpa: float = 65.0,
) -> RankingBreakdown:
    """Compute weighted CareerOS v1.1 job score (0-100) with Relocation Intelligence."""
    tier = location_tier or classify_location_tier(location)
    loc_score = LOCATION_SCORES.get(tier, 50.0)
    comp_score = min(100.0, max(0.0, (compensation_lpa / target_lpa) * 100.0)) if compensation_lpa > 0 else 40.0

    total = (
        technical_suitability * WEIGHTS["technical_suitability"]
        + comp_score * WEIGHTS["compensation"]
        + company_and_growth * WEIGHTS["company_and_growth"]
        + loc_score * WEIGHTS["location_preference"]
        + role_quality * WEIGHTS["role_quality"]
        + work_arrangement * WEIGHTS["work_arrangement"]
    )

    relocation = evaluate_relocation(
        location=location,
        location_tier=tier,
        compensation_lpa=compensation_lpa,
        relocation_support_offered=relocation_support_offered,
        office_attendance=office_attendance,
    )

    return RankingBreakdown(
        total_score=round(total, 2),
        location_score=loc_score,
        compensation_score=round(comp_score, 2),
        technical_suitability=technical_suitability,
        company_and_growth=company_and_growth,
        role_quality=role_quality,
        work_arrangement=work_arrangement,
        relocation=relocation,
    )
