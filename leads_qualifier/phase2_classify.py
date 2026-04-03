"""
Phase 2: Lead Classification (Web Research)
=============================================
Classifies INCONCLUSIVE leads from Phase 1 into TIER 2 or TIER 3
using Perplexity API with web search.

Usage:
    python phase2_classify.py input.csv output.csv

Requirements:
    pip install aiohttp pandas python-dotenv tqdm

Setup:
    1. Get Perplexity API key from https://www.perplexity.ai/settings/api
    2. Create .env file with: PERPLEXITY_API_KEY=your_key_here
    3. Ensure prompts/phase2_prompt.txt exists in the same directory
    4. Run the script
"""

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import aiohttp
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# ============================================================================
# CONFIGURATION
# ============================================================================

PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")
PERPLEXITY_API_URL = "https://api.perplexity.ai/chat/completions"

REQUESTS_PER_MINUTE = 50
BATCH_SIZE = 1
DELAY_BETWEEN_REQUESTS = 1
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5

MODEL = "sonar"

# ============================================================================
# LOAD PROMPT
# ============================================================================

def load_prompt(filename: str = "prompts/phase2_prompt.txt") -> str:
    """Load the classification prompt from a file."""
    prompt_path = Path(__file__).parent / filename

    if not prompt_path.exists():
        raise FileNotFoundError(
            f"Prompt file not found: {prompt_path}\n"
            f"Please create '{filename}' relative to this script."
        )

    with open(prompt_path, 'r', encoding='utf-8') as f:
        return f.read()


try:
    CLASSIFICATION_PROMPT = load_prompt()
except FileNotFoundError as e:
    print(f"ERROR: {e}")
    sys.exit(1)

# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class CompanyResult:
    """Holds the classification result for a company."""
    original_row: dict
    tier: Optional[int] = None
    reasons: Optional[list] = None
    error: Optional[str] = None

    @property
    def status(self) -> str:
        if self.error:
            return "UNCLASSIFIED"
        return f"TIER {self.tier}"

    @property
    def reasons_formatted(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        if self.reasons:
            return " | ".join(self.reasons)
        return ""

# ============================================================================
# API CLIENT
# ============================================================================

class PerplexityClient:
    """Async client for Perplexity API with rate limiting."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.semaphore = asyncio.Semaphore(BATCH_SIZE)
        self.request_times = []

    async def _rate_limit(self):
        """Enforce rate limiting."""
        now = time.time()
        self.request_times = [t for t in self.request_times if now - t < 60]

        if len(self.request_times) >= REQUESTS_PER_MINUTE:
            wait_time = 60 - (now - self.request_times[0])
            if wait_time > 0:
                await asyncio.sleep(wait_time)

        await asyncio.sleep(DELAY_BETWEEN_REQUESTS)
        self.request_times.append(time.time())

    @staticmethod
    def extract_domain(website: str) -> str:
        """Extract domain from URL."""
        if not website:
            return ""
        parsed = urlparse(website if website.startswith('http') else f"https://{website}")
        return parsed.netloc.replace('www.', '')

    async def classify_company(
        self,
        session: aiohttp.ClientSession,
        company_name: str,
        website: str,
        employees: str,
        country: str,
        keywords: str = ""
    ) -> tuple[Optional[int], Optional[list], Optional[str]]:
        """
        Classify a single company using Perplexity API.
        Returns: (tier, reasons, error)
        """
        async with self.semaphore:
            await self._rate_limit()

            domain = self.extract_domain(website)

            # Truncate keywords if too long
            kw = str(keywords)[:1500] if keywords else "None available"

            prompt = CLASSIFICATION_PROMPT.format(
                company_name=company_name,
                website=website or "Not provided",
                website_domain=domain,
                employees=employees or "Unknown",
                country=country or "Unknown",
                keywords=kw
            )

            payload = {
                "model": MODEL,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1,
                "max_tokens": 750
            }

            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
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
                            wait = RETRY_DELAY_SECONDS * (attempt + 1)
                            await asyncio.sleep(wait)
                            continue

                        if response.status != 200:
                            error_text = await response.text()
                            return None, None, f"API error {response.status}: {error_text[:100]}"

                        data = await response.json()
                        content = data["choices"][0]["message"]["content"]

                        return self._parse_response(content)

                except asyncio.TimeoutError:
                    if attempt < RETRY_ATTEMPTS - 1:
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
                        continue
                    return None, None, "Request timeout"

                except aiohttp.ClientError as e:
                    if attempt < RETRY_ATTEMPTS - 1:
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
                        continue
                    return None, None, f"Connection error: {str(e)[:50]}"

            return None, None, "Max retries exceeded"

    def _parse_response(self, content: str) -> tuple[Optional[int], Optional[list], Optional[str]]:
        """Parse the JSON response from Perplexity."""
        try:
            content = content.strip()

            # Remove markdown code blocks
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]

            # Find JSON object
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                content = content[start:end]

            content = content.strip()

            result = json.loads(content)
            tier = int(result.get("tier", 3))
            reasons = result.get("reasons", [])

            # Phase 2 only outputs 2 or 3
            if tier not in [2, 3]:
                tier = 2 if tier == 1 else 3

            return tier, reasons, None

        except (json.JSONDecodeError, KeyError, ValueError) as e:
            # Fallback: extract tier from malformed response
            content_lower = content.lower()
            if '"tier": 2' in content_lower or '"tier":2' in content_lower:
                return 2, ["Parsed from non-JSON response"], None
            elif '"tier": 3' in content_lower or '"tier":3' in content_lower:
                return 3, ["Parsed from non-JSON response"], None

            return None, None, f"Failed to parse response: {str(e)[:50]}"

# ============================================================================
# MAIN PROCESSOR
# ============================================================================

async def process_companies(input_file: str, output_file: str):
    """Process all companies from input CSV and write results to output CSV."""

    if not PERPLEXITY_API_KEY:
        print("ERROR: PERPLEXITY_API_KEY not found!")
        print("Create a .env file with: PERPLEXITY_API_KEY=your_key_here")
        print("Get your API key from: https://www.perplexity.ai/settings/api")
        sys.exit(1)

    # Read input
    print(f"Reading {input_file}...")

    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        try:
            df = pd.read_csv(input_file, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(input_file, encoding='latin-1')

    # If this came from Phase 1 output, only process INCONCLUSIVE rows
    if 'Tier' in df.columns:
        inconclusive_mask = df['Tier'] == 'INCONCLUSIVE'
        already_classified = df[~inconclusive_mask].copy()
        df = df[inconclusive_mask].copy()
        print(f"Found {len(df)} INCONCLUSIVE leads to process")
        print(f"Skipping {len(already_classified)} already-classified leads")
        has_prior = True
    else:
        already_classified = pd.DataFrame()
        print(f"Found {len(df)} leads to process")
        has_prior = False

    if len(df) == 0:
        print("No leads to process. Done.")
        sys.exit(0)

    # Validate columns
    if 'Company Name' not in df.columns:
        # Try common variations
        for alt in ['Company name', 'company_name', 'company name', 'CompanyName']:
            if alt in df.columns:
                df = df.rename(columns={alt: 'Company Name'})
                break

    required_cols = ['Company Name', 'Website']
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        print(f"ERROR: Missing columns: {missing}")
        print(f"Found: {list(df.columns)}")
        sys.exit(1)

    if '# Employees' not in df.columns:
        df['# Employees'] = ''
    if 'Country' not in df.columns:
        df['Country'] = ''

    # Process
    results: list[CompanyResult] = []
    client = PerplexityClient(PERPLEXITY_API_KEY)

    async with aiohttp.ClientSession() as session:
        tasks = []
        for idx, row in df.iterrows():
            task = process_single_company(client, session, row.to_dict(), idx)
            tasks.append(task)

        print(f"\nClassifying via Perplexity (rate: {REQUESTS_PER_MINUTE}/min)...")

        for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Processing"):
            result = await coro
            results.append(result)

            # Checkpoint every 50
            if len(results) % 50 == 0:
                write_results(results, already_classified, output_file, df.columns.tolist(), has_prior)

    # Sort back to original order
    results.sort(key=lambda r: r.original_row.get('_index', 0))

    # Final write
    write_results(results, already_classified, output_file, df.columns.tolist(), has_prior)

    # Summary
    print_summary(results, output_file)


async def process_single_company(
    client: PerplexityClient,
    session: aiohttp.ClientSession,
    row: dict,
    index: int
) -> CompanyResult:
    """Process a single company."""
    row['_index'] = index

    company_name = str(row.get('Company Name', '')).strip()
    website = str(row.get('Website', '')).strip()
    employees = str(row.get('# Employees', '')).strip()
    country = str(row.get('Country', '')).strip()

    # Find keywords field
    keywords = ""
    for col in ['Keywords', 'keywords', 'KEYWORDS']:
        if col in row:
            keywords = str(row.get(col, '')).strip()
            if keywords and keywords.lower() not in ('nan', 'none', ''):
                break
            keywords = ""

    # Skip if no company name
    if not company_name or company_name.lower() == 'nan':
        return CompanyResult(original_row=row, error="Missing company name")

    # Skip if no website (should have been caught in Phase 1, but just in case)
    if not website or website.lower() in ('nan', 'none', ''):
        return CompanyResult(original_row=row, tier=3, reasons=["No website — cannot verify"])

    tier, reasons, error = await client.classify_company(
        session, company_name, website, employees, country, keywords
    )

    return CompanyResult(
        original_row=row,
        tier=tier,
        reasons=reasons,
        error=error
    )


def write_results(
    results: list[CompanyResult],
    already_classified: pd.DataFrame,
    output_file: str,
    original_columns: list,
    has_prior: bool
):
    """Write results to CSV, merging with already-classified leads if needed."""
    rows = []
    for r in results:
        row = {k: v for k, v in r.original_row.items() if k != '_index'}
        row['Tier'] = r.status
        row['Why'] = r.reasons_formatted
        rows.append(row)

    new_df = pd.DataFrame(rows)

    # Merge with already-classified leads from Phase 1
    if has_prior and len(already_classified) > 0:
        output_df = pd.concat([already_classified, new_df], ignore_index=True)
    else:
        output_df = new_df

    # Ensure Tier and Why columns are at the end
    base_cols = [c for c in original_columns if c not in ('_index', 'Tier', 'Why')]
    output_columns = base_cols + ['Tier', 'Why']
    # Only keep columns that exist
    output_columns = [c for c in output_columns if c in output_df.columns]

    output_df = output_df.reindex(columns=output_columns)

    if output_file.endswith('.xlsx'):
        output_df.to_excel(output_file, index=False)
    else:
        output_df.to_csv(output_file, index=False, encoding='utf-8')


def print_summary(results: list[CompanyResult], output_file: str):
    """Print processing summary."""
    tier_counts = {2: 0, 3: 0, 'UNCLASSIFIED': 0}

    for r in results:
        if r.error:
            tier_counts['UNCLASSIFIED'] += 1
        else:
            tier_counts.get(r.tier, 0)
            tier_counts[r.tier] = tier_counts.get(r.tier, 0) + 1

    total = len(results)
    print("\n" + "=" * 50)
    print("PHASE 2 COMPLETE")
    print("=" * 50)
    print(f"Total processed:   {total}")
    print(f"  TIER 2:          {tier_counts.get(2, 0):>4}  ({tier_counts.get(2, 0)/total*100:.1f}%)")
    print(f"  TIER 3:          {tier_counts.get(3, 0):>4}  ({tier_counts.get(3, 0)/total*100:.1f}%)")
    print(f"  Unclassified:    {tier_counts.get('UNCLASSIFIED', 0):>4}  ({tier_counts.get('UNCLASSIFIED', 0)/total*100:.1f}%)")
    print(f"\nResults saved to: {output_file}")

    # Cost estimate
    avg_tokens = 800
    total_tokens = total * avg_tokens
    estimated_cost = (total_tokens / 1_000_000) * 1.0
    print(f"Estimated cost: ~${estimated_cost:.2f}")


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Phase 2: Lead Classification (Web Research)")
        print("=" * 45)
        print("\nUsage:")
        print("  python phase2_classify.py input.csv [output.csv]")
        print("\nClassifies leads using Perplexity web search.")
        print("Feed it the Phase 1 output — it will only process INCONCLUSIVE rows.")
        print("\nSetup:")
        print("  1. Create .env file with: PERPLEXITY_API_KEY=your_key")
        print("  2. Ensure prompts/phase2_prompt.txt exists")
        print("  3. Install: pip install aiohttp pandas python-dotenv tqdm")
        sys.exit(0)

    input_file = sys.argv[1]

    if not Path(input_file).exists():
        print(f"ERROR: File not found: {input_file}")
        sys.exit(1)

    if len(sys.argv) >= 3:
        output_file = sys.argv[2]
    else:
        p = Path(input_file)
        output_file = str(p.parent / f"{p.stem}_phase2.csv")

    print("Phase 2: Lead Classification (Web Research)")
    print("=" * 45)

    asyncio.run(process_companies(input_file, output_file))


if __name__ == "__main__":
    main()