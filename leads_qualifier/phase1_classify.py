"""
Phase 1: Lead Classification (Apollo Fields Only)
===================================================
Classifies companies into TIER 2, TIER 3, or INCONCLUSIVE
using structured Apollo data. No web search.

Uses OpenAI GPT for edge cases, but most classification
is done via simple field logic.

Usage:
    python phase1_classify.py input.csv output.csv

Requirements:
    pip install openai pandas python-dotenv tqdm

Setup:
    1. Create .env file with: OPENAI_API_KEY=your_key_here
    2. Run the script
"""

import sys
from pathlib import Path
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta

import pandas as pd
from tqdm import tqdm


# ============================================================================
# FIELD PARSING HELPERS
# ============================================================================

def parse_currency(value) -> float | None:
    """Parse currency/number field. Returns float or None."""
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).replace("$", "").replace(",", "").replace(" ", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_date(value) -> datetime | None:
    """Parse date field. Returns datetime or None."""
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).strip()
    # Try common formats
    for fmt in [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S+00:00",
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
    ]:
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def parse_employees(value) -> int | None:
    """Parse employee count. Returns int or None."""
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).replace(",", "").strip()
    try:
        return int(float(s))
    except ValueError:
        return None


def has_website(value) -> bool:
    """Check if website field has a real value."""
    if pd.isna(value) or value is None:
        return False
    s = str(value).strip().lower()
    if s in ("", "nan", "none", "n/a", "na", "-"):
        return False
    return True


# ============================================================================
# CLASSIFICATION LOGIC
# ============================================================================

def classify_lead(row: dict) -> tuple[str, str]:
    """
    Classify a single lead using Apollo fields only.
    
    Returns: (tier, reason)
        tier: "TIER 2", "TIER 3", or "INCONCLUSIVE"
        reason: explanation string
    """
    
    revenue = parse_currency(row.get("Annual Revenue"))
    funding_amount = parse_currency(row.get("Latest Funding Amount"))
    raised_at = parse_date(row.get("Last Raised At"))
    website = row.get("Website")
    
    now = datetime.now(timezone.utc)
    
    # ------------------------------------------------------------------
    # TIER 3: No website
    # ------------------------------------------------------------------
    if not has_website(website):
        return "TIER 3", "No website provided"
    
    # ------------------------------------------------------------------
    # TIER 2: Funding within 12 months (any amount)
    # ------------------------------------------------------------------
    if raised_at is not None and funding_amount is not None:
        months_since_funding = (now.year - raised_at.year) * 12 + (now.month - raised_at.month)
        
        if months_since_funding <= 12:
            amt_display = f"${funding_amount:,.0f}" if funding_amount else "undisclosed"
            return "TIER 2", f"Funded {amt_display} within last 12 months ({raised_at.strftime('%Y-%m')})"
        
        # TIER 2: Funding 12-24 months ago AND $2M+
        if months_since_funding <= 24 and funding_amount >= 2_000_000:
            return "TIER 2", f"Funded ${funding_amount:,.0f} within last 24 months ({raised_at.strftime('%Y-%m')}) — large raise"
        
        # Funding 12-24 months under $2M — weak signal, inconclusive
        if months_since_funding <= 24 and funding_amount < 2_000_000:
            # Don't auto-classify, but note it for Phase 2
            pass
        
        # Funding 2+ years ago — irrelevant
        # Fall through to other checks
    
    # ------------------------------------------------------------------
    # TIER 2: Annual Revenue $1M+
    # ------------------------------------------------------------------
    if revenue is not None and revenue >= 1_000_000:
        return "TIER 2", f"Annual revenue ${revenue:,.0f}"
    
    # ------------------------------------------------------------------
    # INCONCLUSIVE: Not enough data to decide
    # ------------------------------------------------------------------
    reasons = []
    
    if revenue is not None:
        reasons.append(f"revenue=${revenue:,.0f}")
    else:
        reasons.append("no revenue data")
    
    if funding_amount is not None and raised_at is not None:
        months_ago = (now.year - raised_at.year) * 12 + (now.month - raised_at.month)
        reasons.append(f"funding=${funding_amount:,.0f} ({months_ago}mo ago)")
    else:
        reasons.append("no funding data")
    
    employees = parse_employees(row.get("# Employees"))
    if employees is not None:
        reasons.append(f"employees={employees}")
    else:
        reasons.append("no employee data")
    
    return "INCONCLUSIVE", "Insufficient Apollo data: " + ", ".join(reasons)


# ============================================================================
# MAIN PROCESSOR
# ============================================================================

def process(input_file: str, output_file: str):
    """Process all leads from input CSV."""
    
    print(f"Reading {input_file}...")
    
    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        try:
            df = pd.read_csv(input_file, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(input_file, encoding='latin-1')
    
    print(f"Found {len(df)} leads to classify\n")
    
    # Validate required columns exist
    # We need at minimum: Website. Everything else is optional.
    if 'Website' not in df.columns:
        print(f"ERROR: Missing 'Website' column")
        print(f"Found columns: {list(df.columns)}")
        sys.exit(1)
    
    tiers = []
    reasons = []
    
    tier_counts = {"TIER 2": 0, "TIER 3": 0, "INCONCLUSIVE": 0}
    
    for idx, row in tqdm(df.iterrows(), total=len(df), desc="Classifying"):
        tier, reason = classify_lead(row.to_dict())
        tiers.append(tier)
        reasons.append(reason)
        tier_counts[tier] += 1
    
    # Add columns to dataframe
    df["Tier"] = tiers
    df["Why"] = reasons
    
    # Write output
    if output_file.endswith('.xlsx'):
        df.to_excel(output_file, index=False)
    else:
        df.to_csv(output_file, index=False, encoding='utf-8')
    
    # Summary
    total = len(df)
    print("\n" + "=" * 50)
    print("PHASE 1 COMPLETE")
    print("=" * 50)
    print(f"Total leads:       {total}")
    print(f"  TIER 2 (auto):   {tier_counts['TIER 2']:>4}  ({tier_counts['TIER 2']/total*100:.1f}%)")
    print(f"  TIER 3 (auto):   {tier_counts['TIER 3']:>4}  ({tier_counts['TIER 3']/total*100:.1f}%)")
    print(f"  INCONCLUSIVE:    {tier_counts['INCONCLUSIVE']:>4}  ({tier_counts['INCONCLUSIVE']/total*100:.1f}%)")
    print(f"\nResults saved to: {output_file}")
    print(f"\nCost: $0.00 (no API calls needed — pure field logic)")
    print(f"\nNEXT STEP:")
    print(f"  1. Review the TIER 2 and TIER 3 classifications")
    print(f"  2. Filter for INCONCLUSIVE rows")
    print(f"  3. Feed INCONCLUSIVE rows into phase2_classify.py")


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Phase 1: Lead Classification (Apollo Fields)")
        print("=" * 45)
        print("\nUsage:")
        print("  python phase1_classify.py input.csv [output.csv]")
        print("\nClassifies leads using structured Apollo data only.")
        print("No API calls. No web search. Instant results.")
        print("\nRequired columns: Website")
        print("Optional columns: Annual Revenue, Latest Funding Amount,")
        print("                  Last Raised At, # Employees")
        sys.exit(0)
    
    input_file = sys.argv[1]
    
    if not Path(input_file).exists():
        print(f"ERROR: File not found: {input_file}")
        sys.exit(1)
    
    if len(sys.argv) >= 3:
        output_file = sys.argv[2]
    else:
        p = Path(input_file)
        output_file = str(p.parent / f"{p.stem}_phase1.csv")
    
    process(input_file, output_file)


if __name__ == "__main__":
    main()
