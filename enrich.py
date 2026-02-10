"""
Lead Enrichment Script
=======================
Enriches classified leads with email merge fields (niche, tech_stack).
Outputs split CSVs ready for Instantly upload.

Usage:
    python enrich.py tier1 input.csv [output_dir]
    python enrich.py tier2 input.csv [output_dir]
    python enrich.py tier3 input.csv [output_dir]

Requirements:
    pip install openai aiohttp pandas python-dotenv tqdm

Setup:
    .env file with:
        OPENAI_API_KEY=your_key_here
        PERPLEXITY_API_KEY=your_key_here
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import aiohttp
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI
from tqdm import tqdm

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")
PERPLEXITY_API_URL = "https://api.perplexity.ai/chat/completions"

GPT_MODEL = "gpt-4o-mini"
PERPLEXITY_MODEL = "sonar"

DELAY_BETWEEN_REQUESTS = 1
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5


# ============================================================================
# PROMPT LOADING
# ============================================================================

def load_prompt(filename: str) -> str:
    prompt_path = Path(__file__).parent / "prompts" / filename
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt not found: {prompt_path}")
    with open(prompt_path, 'r', encoding='utf-8') as f:
        return f.read()


# ============================================================================
# HELPERS
# ============================================================================

def safe_str(value, default="") -> str:
    """Safely convert a value to string, handling NaN/None."""
    if pd.isna(value) or value is None:
        return default
    s = str(value).strip()
    if s.lower() in ('nan', 'none'):
        return default
    return s


def find_column(df: pd.DataFrame, names: list[str]) -> Optional[str]:
    """Find a column by trying multiple name variations."""
    for name in names:
        if name in df.columns:
            return name
    return None


def parse_json_response(content: str) -> dict:
    """Parse JSON from potentially messy LLM response."""
    content = content.strip()

    if "```" in content:
        content = content.split("```")[1].split("```")[0]
        if content.startswith("json"):
            content = content[4:]

    start = content.find("{")
    end = content.rfind("}") + 1
    if start != -1 and end > start:
        content = content[start:end]

    return json.loads(content.strip())


# ============================================================================
# TIER 1: PERPLEXITY ENRICHMENT
# ============================================================================

async def enrich_tier1(input_file: str, output_dir: str):
    """Enrich Tier 1 leads using Perplexity web search."""

    if not PERPLEXITY_API_KEY:
        print("ERROR: PERPLEXITY_API_KEY not found in .env")
        sys.exit(1)

    prompt_template = load_prompt("enrich_tier1_prompt.txt")
    df = read_input(input_file, tier_filter="TIER 1")

    print(f"Enriching {len(df)} Tier 1 leads via Perplexity...\n")

    # Find columns
    col_email = find_column(df, ['Email', 'email', 'EMAIL'])
    col_fname = find_column(df, ['First Name', 'First name', 'first_name', 'first name'])
    col_company = find_column(df, ['Company Name', 'Company name', 'company_name', 'company name'])
    col_website = find_column(df, ['Website', 'website'])
    col_keywords = find_column(df, ['Keywords', 'keywords'])
    col_technologies = find_column(df, ['Technologies', 'technologies'])

    if not col_email or not col_fname or not col_company:
        print(f"ERROR: Missing required columns (Email, First Name, Company Name)")
        print(f"Found: {list(df.columns)}")
        sys.exit(1)

    results = []

    async with aiohttp.ClientSession() as session:
        for idx, row in tqdm(df.iterrows(), total=len(df), desc="Tier 1"):
            company = safe_str(row.get(col_company))
            website = safe_str(row.get(col_website))
            keywords = safe_str(row.get(col_keywords)) if col_keywords else ""
            technologies = safe_str(row.get(col_technologies)) if col_technologies else ""

            niche, tech_stack = await perplexity_enrich(
                session, prompt_template, company, website, keywords, technologies
            )

            results.append({
                'email': safe_str(row.get(col_email)),
                'first_name': safe_str(row.get(col_fname)),
                'company_name': company,
                'niche': niche,
                'tech_stack': tech_stack,
                'open_role': '',  # Blank for manual fill
            })

            await asyncio.sleep(DELAY_BETWEEN_REQUESTS)

    # Write single CSV
    out_df = pd.DataFrame(results)
    out_path = Path(output_dir) / "tier1_instantly.csv"
    out_df.to_csv(out_path, index=False, encoding='utf-8')

    print(f"\n{'='*50}")
    print(f"TIER 1 ENRICHMENT COMPLETE")
    print(f"{'='*50}")
    print(f"Leads: {len(out_df)}")
    print(f"Output: {out_path}")
    print(f"\nNEXT: Fill in the 'open_role' column manually, then upload to Instantly.")


async def perplexity_enrich(
    session: aiohttp.ClientSession,
    prompt_template: str,
    company_name: str,
    website: str,
    keywords: str,
    technologies: str
) -> tuple[str, str]:
    """Call Perplexity to get niche and tech_stack."""

    prompt = prompt_template.format(
        company_name=company_name,
        website=website or "Not provided",
        keywords=keywords[:1500] if keywords else "None",
        technologies=technologies[:1500] if technologies else "None"
    )

    headers = {
        "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": PERPLEXITY_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 200
    }

    for attempt in range(RETRY_ATTEMPTS):
        try:
            async with session.post(
                PERPLEXITY_API_URL,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60)
            ) as response:

                if response.status == 429:
                    await asyncio.sleep(RETRY_DELAY_SECONDS * (attempt + 1))
                    continue

                if response.status != 200:
                    return "general", "web development"

                data = await response.json()
                content = data["choices"][0]["message"]["content"]
                result = parse_json_response(content)

                niche = result.get("niche", "general")
                tech_stack = result.get("tech_stack", "web development")

                # Validate niche
                if niche not in ("ecommerce", "mobile", "marketing", "general"):
                    niche = "general"

                return niche, tech_stack

        except (asyncio.TimeoutError, aiohttp.ClientError, json.JSONDecodeError):
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            return "general", "web development"

    return "general", "web development"


# ============================================================================
# TIER 2: GPT ENRICHMENT
# ============================================================================

def enrich_tier2(input_file: str, output_dir: str):
    """Enrich Tier 2 leads using GPT on keywords/technologies."""

    if not OPENAI_API_KEY:
        print("ERROR: OPENAI_API_KEY not found in .env")
        sys.exit(1)

    prompt_template = load_prompt("enrich_tier2_prompt.txt")
    df = read_input(input_file, tier_filter="TIER 2")

    print(f"Enriching {len(df)} Tier 2 leads via GPT...\n")

    col_email = find_column(df, ['Email', 'email', 'EMAIL'])
    col_fname = find_column(df, ['First Name', 'First name', 'first_name', 'first name'])
    col_company = find_column(df, ['Company Name', 'Company name', 'company_name', 'company name'])
    col_keywords = find_column(df, ['Keywords', 'keywords'])
    col_technologies = find_column(df, ['Technologies', 'technologies'])

    if not col_email or not col_fname or not col_company:
        print(f"ERROR: Missing required columns")
        print(f"Found: {list(df.columns)}")
        sys.exit(1)

    client = OpenAI(api_key=OPENAI_API_KEY)

    # Buckets
    ecommerce = []
    mobile = []
    marketing = []
    general = []
    review = []

    for idx, row in tqdm(df.iterrows(), total=len(df), desc="Tier 2"):
        company = safe_str(row.get(col_company))
        keywords = safe_str(row.get(col_keywords)) if col_keywords else ""
        technologies = safe_str(row.get(col_technologies)) if col_technologies else ""

        niche, tech_stack, confidence = gpt_enrich(
            client, prompt_template, company, keywords, technologies
        )

        lead = {
            'email': safe_str(row.get(col_email)),
            'first_name': safe_str(row.get(col_fname)),
            'company_name': company,
            'tech_stack': tech_stack,
        }

        if confidence == "low":
            lead['suggested_niche'] = niche
            review.append(lead)
        elif niche == "ecommerce":
            ecommerce.append(lead)
        elif niche == "mobile":
            mobile.append(lead)
        elif niche == "marketing":
            marketing.append(lead)
        else:
            lead['niche'] = niche
            general.append(lead)

        # Rate limit
        if (idx + 1) % 20 == 0:
            time.sleep(1)

    # Write split CSVs
    out_dir = Path(output_dir)

    files_written = []

    if ecommerce:
        p = out_dir / "tier2_ecommerce.csv"
        pd.DataFrame(ecommerce).to_csv(p, index=False)
        files_written.append(("eCommerce (T2)", len(ecommerce), p))

    if mobile:
        p = out_dir / "tier2_mobile.csv"
        pd.DataFrame(mobile).to_csv(p, index=False)
        files_written.append(("Mobile (T3)", len(mobile), p))

    if marketing:
        p = out_dir / "tier2_marketing.csv"
        pd.DataFrame(marketing).to_csv(p, index=False)
        files_written.append(("Marketing (T4)", len(marketing), p))

    if general:
        p = out_dir / "tier2_general.csv"
        pd.DataFrame(general).to_csv(p, index=False)
        files_written.append(("General (T5)", len(general), p))

    if review:
        p = out_dir / "tier2_review.csv"
        pd.DataFrame(review).to_csv(p, index=False)
        files_written.append(("Review (manual)", len(review), p))

    print(f"\n{'='*50}")
    print(f"TIER 2 ENRICHMENT COMPLETE")
    print(f"{'='*50}")
    print(f"Total leads: {len(df)}")
    for label, count, path in files_written:
        print(f"  {label:25s} {count:>4}  → {path}")

    if review:
        print(f"\nACTION NEEDED: Review {len(review)} leads in tier2_review.csv")
        print(f"  Check 'suggested_niche' column, correct if needed,")
        print(f"  then move rows to the appropriate niche CSV.")


def gpt_enrich(
    client: OpenAI,
    prompt_template: str,
    company_name: str,
    keywords: str,
    technologies: str
) -> tuple[str, str, str]:
    """Call GPT to get niche, tech_stack, and confidence."""

    prompt = prompt_template.format(
        company_name=company_name,
        keywords=keywords[:1500] if keywords else "None available",
        technologies=technologies[:1500] if technologies else "None available"
    )

    try:
        response = client.chat.completions.create(
            model=GPT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=150
        )

        content = response.choices[0].message.content.strip()
        result = parse_json_response(content)

        niche = result.get("niche", "general")
        tech_stack = result.get("tech_stack", "web development")
        confidence = result.get("confidence", "low")

        if niche not in ("ecommerce", "mobile", "marketing", "general"):
            niche = "general"

        if confidence not in ("high", "low"):
            confidence = "low"

        return niche, tech_stack, confidence

    except Exception:
        return "general", "web development", "low"


# ============================================================================
# TIER 3: GPT ENRICHMENT (LIGHT)
# ============================================================================

def enrich_tier3(input_file: str, output_dir: str):
    """Enrich Tier 3 leads — just niche from keywords. Light touch."""

    if not OPENAI_API_KEY:
        print("ERROR: OPENAI_API_KEY not found in .env")
        sys.exit(1)

    prompt_template = load_prompt("enrich_tier2_prompt.txt")  # Reuse same prompt
    df = read_input(input_file, tier_filter="TIER 3")

    print(f"Enriching {len(df)} Tier 3 leads via GPT...\n")

    col_email = find_column(df, ['Email', 'email', 'EMAIL'])
    col_fname = find_column(df, ['First Name', 'First name', 'first_name', 'first name'])
    col_keywords = find_column(df, ['Keywords', 'keywords'])
    col_technologies = find_column(df, ['Technologies', 'technologies'])

    if not col_email or not col_fname:
        print(f"ERROR: Missing required columns (Email, First Name)")
        print(f"Found: {list(df.columns)}")
        sys.exit(1)

    client = OpenAI(api_key=OPENAI_API_KEY)
    results = []

    for idx, row in tqdm(df.iterrows(), total=len(df), desc="Tier 3"):
        company = safe_str(row.get(find_column(df, ['Company Name', 'Company name', 'company_name']), ''))
        keywords = safe_str(row.get(col_keywords)) if col_keywords else ""
        technologies = safe_str(row.get(col_technologies)) if col_technologies else ""

        niche, _, _ = gpt_enrich(client, prompt_template, company, keywords, technologies)

        results.append({
            'email': safe_str(row.get(col_email)),
            'first_name': safe_str(row.get(col_fname)),
            'niche': niche,
        })

        if (idx + 1) % 20 == 0:
            time.sleep(1)

    out_df = pd.DataFrame(results)
    out_path = Path(output_dir) / "tier3_instantly.csv"
    out_df.to_csv(out_path, index=False, encoding='utf-8')

    print(f"\n{'='*50}")
    print(f"TIER 3 ENRICHMENT COMPLETE")
    print(f"{'='*50}")
    print(f"Leads: {len(out_df)}")
    print(f"Output: {out_path}")


# ============================================================================
# INPUT READING
# ============================================================================

def read_input(input_file: str, tier_filter: Optional[str] = None) -> pd.DataFrame:
    """Read input CSV/XLSX and optionally filter by tier."""

    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        try:
            df = pd.read_csv(input_file, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(input_file, encoding='latin-1')

    if tier_filter and 'Tier' in df.columns:
        df = df[df['Tier'] == tier_filter].copy()
        print(f"Filtered to {len(df)} {tier_filter} leads")

    if len(df) == 0:
        print(f"No leads found{f' with Tier={tier_filter}' if tier_filter else ''}. Exiting.")
        sys.exit(0)

    return df


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    if len(sys.argv) < 3:
        print("Lead Enrichment Script")
        print("=" * 40)
        print("\nUsage:")
        print("  python enrich.py tier1 input.csv [output_dir]")
        print("  python enrich.py tier2 input.csv [output_dir]")
        print("  python enrich.py tier3 input.csv [output_dir]")
        print("\nTier 1: Perplexity web search (best accuracy)")
        print("Tier 2: GPT keywords analysis (splits into niche CSVs)")
        print("Tier 3: GPT keywords light (just niche for nurture)")
        print("\nOutput: Split CSVs ready for Instantly upload")
        print("\nSetup:")
        print("  .env with OPENAI_API_KEY and PERPLEXITY_API_KEY")
        print("  pip install openai aiohttp pandas python-dotenv tqdm")
        sys.exit(0)

    tier = sys.argv[1].lower()
    input_file = sys.argv[2]

    if not Path(input_file).exists():
        print(input_file)
        print(f"ERROR: File not found: {input_file}")
        sys.exit(1)

    # Output directory
    if len(sys.argv) >= 4:
        output_dir = sys.argv[3]
    else:
        output_dir = str(Path(input_file).parent / "instantly_ready")

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    if tier == "tier1":
        asyncio.run(enrich_tier1(input_file, output_dir))
    elif tier == "tier2":
        enrich_tier2(input_file, output_dir)
    elif tier == "tier3":
        enrich_tier3(input_file, output_dir)
    else:
        print(f"ERROR: Unknown tier '{tier}'. Use: tier1, tier2, or tier3")
        sys.exit(1)


if __name__ == "__main__":
    main()
