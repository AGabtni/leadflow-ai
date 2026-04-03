"""
Phase 1: Lead Classification (Apollo Fields + GPT Keyword Check)
=================================================================
Classifies companies into TIER 2, TIER 3, or INCONCLUSIVE
using structured Apollo data. GPT validates TIER 2 results
to catch non-agencies.

Usage:
    python phase1_classify.py input.csv output.csv

Requirements:
    pip install openai pandas python-dotenv tqdm

Setup:
    1. Create .env file with: OPENAI_API_KEY=your_key_here
    2. Run the script
"""

import sys
import os
import json
import time
from pathlib import Path
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from tqdm import tqdm
from openai import OpenAI

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = "gpt-4o-mini"

# ============================================================================
# GPT AGENCY CHECK
# ============================================================================

AGENCY_CHECK_PROMPT = """Given this company's name and keywords, is this a dev/web/software AGENCY that builds websites, apps, or software FOR CLIENTS?

Or is it something else? (SaaS product company, internal IT department, staffing/recruiting firm, consulting-only with no dev work, non-tech company, healthcare/finance/legal company that happens to use tech)

Company: {company_name}
Keywords: {keywords}

RULES:
- If keywords are mostly about THEIR OWN PRODUCT (e.g. "billing software", "patient management", "HR platform") → false. They sell software, they don't build it for clients.
- If keywords are about BUILDING THINGS FOR OTHERS (e.g. "web development", "custom software", "mobile app development", "UI/UX", "eCommerce") → true. They're an agency.
- If keywords mix both or are unclear → true. Be conservative. When in doubt, say true.
- Staffing/recruiting firms that place developers are NOT agencies → false.
- IT consulting firms that only do strategy/advisory with no dev work → false.
- Companies where "software development" appears but 90% of keywords are about a specific industry vertical product → false.

Respond ONLY with valid JSON. No other text.
{{"is_agency": true}}
or
{{"is_agency": false, "reason": "short reason"}}"""


def check_is_agency(client: OpenAI, company_name: str, keywords: str) -> tuple[bool, str]:
    """
    Ask GPT if this company is actually a dev/web/software agency.
    Returns: (is_agency, reason)
    """
    if not keywords or str(keywords).strip().lower() in ('', 'nan', 'none'):
        return True, "No keywords available — assumed agency"

    prompt = AGENCY_CHECK_PROMPT.format(
        company_name=company_name,
        keywords=str(keywords)[:1500]
    )

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=100
        )

        content = response.choices[0].message.content.strip()

        if "```" in content:
            content = content.split("```")[1].split("```")[0]
            if content.startswith("json"):
                content = content[4:]

        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            content = content[start:end]

        result = json.loads(content)
        is_agency = result.get("is_agency", True)
        reason = result.get("reason", "")

        return is_agency, reason

    except Exception as e:
        return True, f"GPT check failed: {str(e)[:50]} — assumed agency"


# ============================================================================
# FIELD PARSING HELPERS
# ============================================================================

def parse_currency(value) -> float | None:
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).replace("$", "").replace(",", "").replace(" ", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_date(value) -> datetime | None:
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).strip()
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
    if pd.isna(value) or value == "" or value is None:
        return None
    s = str(value).replace(",", "").strip()
    try:
        return int(float(s))
    except ValueError:
        return None


def has_website(value) -> bool:
    if pd.isna(value) or value is None:
        return False
    s = str(value).strip().lower()
    if s in ("", "nan", "none", "n/a", "na", "-"):
        return False
    return True


# ============================================================================
# FIELD-BASED CLASSIFICATION
# ============================================================================

def classify_by_fields(row: dict) -> tuple[str, str]:
    revenue = parse_currency(row.get("Annual Revenue"))
    funding_amount = parse_currency(row.get("Latest Funding Amount"))
    raised_at = parse_date(row.get("Last Raised At"))
    website = row.get("Website")

    now = datetime.now(timezone.utc)

    # TIER 3: No website
    if not has_website(website):
        return "TIER 3", "No website provided"

    # TIER 2: Funding within 12 months (any amount)
    if raised_at is not None and funding_amount is not None:
        months_since_funding = (now.year - raised_at.year) * 12 + (now.month - raised_at.month)

        if months_since_funding <= 12:
            amt_display = f"${funding_amount:,.0f}" if funding_amount else "undisclosed"
            return "TIER 2", f"Funded {amt_display} within last 12 months ({raised_at.strftime('%Y-%m')})"

        if months_since_funding <= 24 and funding_amount >= 2_000_000:
            return "TIER 2", f"Funded ${funding_amount:,.0f} within last 24 months ({raised_at.strftime('%Y-%m')}) — large raise"

    # Handle undisclosed funding amount
    if raised_at is not None and (funding_amount is None or funding_amount == 0):
        months_since_funding = (now.year - raised_at.year) * 12 + (now.month - raised_at.month)
        if months_since_funding <= 12:
            return "TIER 2", f"Funding round within last 12 months ({raised_at.strftime('%Y-%m')}) — amount undisclosed"

    # TIER 2: Annual Revenue $1M+
    if revenue is not None and revenue >= 1_000_000:
        return "TIER 2", f"Annual revenue ${revenue:,.0f}"

    # INCONCLUSIVE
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
    print(f"Reading {input_file}...")

    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        try:
            df = pd.read_csv(input_file, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(input_file, encoding='latin-1')

    print(f"Found {len(df)} leads to classify\n")

    if 'Website' not in df.columns:
        print(f"ERROR: Missing 'Website' column")
        print(f"Found columns: {list(df.columns)}")
        sys.exit(1)

    # ------------------------------------------------------------------
    # STEP 1: Field-based classification
    # ------------------------------------------------------------------
    print("Step 1: Field-based classification...")

    tiers = []
    reasons = []
    tier_counts = {"TIER 2": 0, "TIER 3": 0, "INCONCLUSIVE": 0}

    for idx, row in tqdm(df.iterrows(), total=len(df), desc="Fields"):
        tier, reason = classify_by_fields(row.to_dict())
        tiers.append(tier)
        reasons.append(reason)
        tier_counts[tier] += 1

    df["Tier"] = tiers
    df["Why"] = reasons

    print(f"\n  Field results:")
    print(f"    TIER 2:        {tier_counts['TIER 2']:>4}")
    print(f"    TIER 3:        {tier_counts['TIER 3']:>4}")
    print(f"    INCONCLUSIVE:  {tier_counts['INCONCLUSIVE']:>4}")

    # ------------------------------------------------------------------
    # STEP 2: GPT agency check on TIER 2 leads
    # ------------------------------------------------------------------
    tier2_mask = df["Tier"] == "TIER 2"
    tier2_count = tier2_mask.sum()

    if tier2_count == 0:
        print("\nNo TIER 2 leads to verify. Skipping GPT check.")
    elif not OPENAI_API_KEY:
        print("\nWARNING: OPENAI_API_KEY not found. Skipping agency verification.")
        print("Add OPENAI_API_KEY to .env to enable keyword-based agency check.")
    else:
        # Find keywords column
        keywords_col = None
        for col in ['Keywords', 'keywords', 'KEYWORDS']:
            if col in df.columns:
                keywords_col = col
                break

        if keywords_col is None:
            print("\n  WARNING: No 'Keywords' column found. Skipping GPT check.")
        else:
            print(f"\nStep 2: GPT agency check on {tier2_count} TIER 2 leads...")

            client = OpenAI(api_key=OPENAI_API_KEY)
            downgraded = 0
            checked = 0

            tier2_indices = df[tier2_mask].index.tolist()

            for idx in tqdm(tier2_indices, desc="GPT check"):
                row = df.loc[idx]

                # Try common column name variations
                company_name = ""
                for col in ['Company Name', 'Company name', 'company_name', 'company name']:
                    if col in df.columns:
                        company_name = str(row.get(col, "")).strip()
                        break

                keywords = str(row.get(keywords_col, "")).strip()

                is_agency, reason = check_is_agency(client, company_name, keywords)
                checked += 1

                if not is_agency:
                    df.at[idx, "Tier"] = "TIER 3"
                    df.at[idx, "Why"] = f"Not an agency: {reason}"
                    downgraded += 1

                # Rate limit buffer
                if checked % 20 == 0:
                    time.sleep(1)

            print(f"\n  GPT check results:")
            print(f"    Checked:     {checked}")
            print(f"    Confirmed:   {checked - downgraded} (kept as TIER 2)")
            print(f"    Downgraded:  {downgraded} (moved to TIER 3 — not agencies)")

    # ------------------------------------------------------------------
    # WRITE OUTPUT
    # ------------------------------------------------------------------
    if output_file.endswith('.xlsx'):
        df.to_excel(output_file, index=False)
    else:
        df.to_csv(output_file, index=False, encoding='utf-8')

    # Final summary
    final_counts = df["Tier"].value_counts().to_dict()
    total = len(df)

    print("\n" + "=" * 50)
    print("PHASE 1 COMPLETE")
    print("=" * 50)
    print(f"Total leads:       {total}")
    print(f"  TIER 2:          {final_counts.get('TIER 2', 0):>4}  ({final_counts.get('TIER 2', 0)/total*100:.1f}%)")
    print(f"  TIER 3:          {final_counts.get('TIER 3', 0):>4}  ({final_counts.get('TIER 3', 0)/total*100:.1f}%)")
    print(f"  INCONCLUSIVE:    {final_counts.get('INCONCLUSIVE', 0):>4}  ({final_counts.get('INCONCLUSIVE', 0)/total*100:.1f}%)")
    print(f"\nResults saved to: {output_file}")
    print(f"\nNEXT STEP:")
    print(f"  1. Review TIER 2 and TIER 3 classifications")
    print(f"  2. Feed this output into phase2_classify.py")
    print(f"     (it will only process INCONCLUSIVE rows)")


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Phase 1: Lead Classification (Fields + GPT Check)")
        print("=" * 50)
        print("\nUsage:")
        print("  python phase1_classify.py input.csv [output.csv]")
        print("\nClassifies leads using Apollo fields, then verifies")
        print("TIER 2 results with GPT to catch non-agencies.")
        print("\nRequired columns: Website")
        print("Optional: Annual Revenue, Latest Funding Amount,")
        print("          Last Raised At, # Employees, Keywords")
        print("\nSetup:")
        print("  1. Create .env with: OPENAI_API_KEY=your_key")
        print("  2. Install: pip install openai pandas python-dotenv tqdm")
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