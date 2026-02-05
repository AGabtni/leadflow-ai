"""
Lead Qualification Automation Script
=====================================
Classifies companies into Tier 1/2/3 using Perplexity API with web search.

Usage:
    python lead_qualifier.py input.csv output.csv

Requirements:
    pip install aiohttp pandas python-dotenv tqdm

Setup:
    1. Get Perplexity API key from https://www.perplexity.ai/settings/api
    2. Create .env file with: PERPLEXITY_API_KEY=your_key_here
    3. Run the script
"""

import asyncio
import csv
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
from dotenv import load_dotenv
from tqdm import tqdm

# Load environment variables
load_dotenv()

# ============================================================================
# CONFIGURATION
# ============================================================================

PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")
PERPLEXITY_API_URL = "https://api.perplexity.ai/chat/completions"

# Rate limiting settings
REQUESTS_PER_MINUTE = 50  # Perplexity's rate limit (adjust if needed)
BATCH_SIZE = 1  # Process this many concurrently
DELAY_BETWEEN_REQUESTS = 1  # 3 seconds between calls
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5

# Model selection (sonar is cheapest with web search)
MODEL = "sonar"  # Options: sonar, sonar-pro, sonar-reasoning

# ============================================================================
# TIER CLASSIFICATION PROMPT
# ============================================================================

def load_prompt(filename: str = "prompts/classification_prompt.txt") -> str:
    """Load the classification prompt from a file."""
    prompt_path = Path(__file__).parent /filename
    
    if not prompt_path.exists():
        raise FileNotFoundError(
            f"Prompt file not found: {prompt_path}\n"
            f"Please create '{filename}' in the same directory as this script."
        )
    
    with open(prompt_path, 'r', encoding='utf-8') as f:
        return f.read()

# Load prompt at module level (cached)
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
        # Remove requests older than 1 minute
        self.request_times = [t for t in self.request_times if now - t < 60]
        
        if len(self.request_times) >= REQUESTS_PER_MINUTE:
            wait_time = 60 - (now - self.request_times[0])
            if wait_time > 0:
                await asyncio.sleep(wait_time)
                
        await asyncio.sleep(DELAY_BETWEEN_REQUESTS) 
        self.request_times.append(time.time())
    
    async def classify_company(
        self, 
        session: aiohttp.ClientSession,
        company_name: str,
        website: str,
        employees: str,
        country: str
    ) -> tuple[Optional[int], Optional[list], Optional[str]]:
        """
        Classify a single company using Perplexity API.
        Returns: (tier, reasons, error)
        """
        async with self.semaphore:
            await self._rate_limit()
            
            prompt = CLASSIFICATION_PROMPT.format(
                company_name=company_name,
                website=website or "Not provided",
                domain=self.extract_domain(website),
                employees=employees or "Unknown",
                country=country or "Unknown"
            )
            
            payload = {
                "model": MODEL,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1,  # Low temp for consistent classification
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
                            # Rate limited - wait and retry
                            wait = RETRY_DELAY_SECONDS * (attempt + 1)
                            await asyncio.sleep(wait)
                            continue
                        
                        if response.status != 200:
                            error_text = await response.text()
                            return None, None, f"API error {response.status}: {error_text[:100]}"
                        
                        data = await response.json()
                        content = data["choices"][0]["message"]["content"]
                        
                        # Parse JSON response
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
            
            # Find JSON object in response
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                content = content[start:end]
            
            content = content.strip()
            
            result = json.loads(content)
            tier = int(result.get("tier", 3))
            reasons = result.get("reasons", [])
            
            if tier not in [1, 2, 3]:
                tier = 3
            
            return tier, reasons, None
            
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            # Fallback: extract tier from malformed response
            content_lower = content.lower()
            if '"tier": 1' in content_lower or '"tier":1' in content_lower:
                return 1, ["Parsed from non-JSON response"], None
            elif '"tier": 2' in content_lower or '"tier":2' in content_lower:
                return 2, ["Parsed from non-JSON response"], None
            elif '"tier": 3' in content_lower or '"tier":3' in content_lower:
                return 3, ["Parsed from non-JSON response"], None
            
            return None, None, f"Failed to parse response: {str(e)[:50]}"


    def extract_domain(self, website:str):
        print(website)
        """Extract domain from URL (e.g., 'https://oryan.com' → 'oryan.com')"""
        if not website:
            return ""
        parsed = urlparse(website if website.startswith('http') else f"https://{website}")
        return parsed.netloc.replace('www.', '')
# ============================================================================
# MAIN PROCESSOR
# ============================================================================

async def process_companies(input_file: str, output_file: str):
    """Process all companies from input CSV and write results to output CSV."""
    
    if not PERPLEXITY_API_KEY:
        print("ERROR: PERPLEXITY_API_KEY not found!")
        print("Please create a .env file with: PERPLEXITY_API_KEY=your_key_here")
        print("Get your API key from: https://www.perplexity.ai/settings/api")
        sys.exit(1)
    
    # Read input CSV
    print(f"Reading {input_file}...")
    
    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        try:
            df = pd.read_csv(input_file, encoding='utf-8')
        except UnicodeDecodeError:
            df = pd.read_csv(input_file, encoding='latin-1')
    print(f"Found {len(df)} companies to process")
    
    # Validate required columns
    required_cols = ['Company Name', 'Website', '# Employees']
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        print(f"ERROR: Missing required columns: {missing}")
        print(f"Found columns: {list(df.columns)}")
        sys.exit(1)
    
    # Add Country column if missing
    if 'Country' not in df.columns:
        df['Country'] = ''
    
    # Prepare results storage
    results: list[CompanyResult] = []
    
    # Create client and session
    client = PerplexityClient(PERPLEXITY_API_KEY)
    
    async with aiohttp.ClientSession() as session:
        # Create tasks for all companies
        tasks = []
        for idx, row in df.iterrows():
            task = process_single_company(
                client, session, row.to_dict(), idx
            )
            tasks.append(task)
        
        # Process with progress bar
        print(f"\nClassifying companies (batch size: {BATCH_SIZE}, rate limit: {REQUESTS_PER_MINUTE}/min)...")
        
        for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Processing"):
            result = await coro
            results.append(result)
            
            # Write incrementally every 50 results (checkpoint)
            if len(results) % 50 == 0:
                write_results(results, output_file, df.columns.tolist())
    
    # Sort results back to original order and write final output
    results.sort(key=lambda r: r.original_row.get('_index', 0))
    write_results(results, output_file, df.columns.tolist())
    
    # Print summary
    print_summary(results, output_file)


async def process_single_company(
    client: PerplexityClient,
    session: aiohttp.ClientSession,
    row: dict,
    index: int
) -> CompanyResult:
    """Process a single company and return result."""
    row['_index'] = index
    
    company_name = str(row.get('Company Name', '')).strip()
    website = str(row.get('Website', '')).strip()
    employees = str(row.get('# Employees', '')).strip()
    country = str(row.get('Country', '')).strip()
    
    # Skip if no company name
    if not company_name or company_name.lower() == 'nan':
        return CompanyResult(
            original_row=row,
            error="Missing company name"
        )
    
    tier, reasons, error = await client.classify_company(
        session, company_name, website, employees, country
    )
    
    return CompanyResult(
        original_row=row,
        tier=tier,
        reasons=reasons,
        error=error
    )


def write_results(results: list[CompanyResult], output_file: str, original_columns: list):
    """Write results to CSV file."""
    rows = []
    for r in results:
        row = {k: v for k, v in r.original_row.items() if k != '_index'}
        row['Tier'] = r.status
        row['Why'] = r.reasons_formatted
        rows.append(row)
    
    # Maintain original column order, add new columns at end
    output_columns = [c for c in original_columns if c != '_index'] + ['Tier', 'Why']
    
    out_df = pd.DataFrame(rows)
    out_df = out_df.reindex(columns=output_columns)
    out_df.to_csv(output_file, index=False, encoding='utf-8')


def print_summary(results: list[CompanyResult], output_file: str):
    """Print processing summary."""
    tier_counts = {1: 0, 2: 0, 3: 0, 'UNCLASSIFIED': 0}
    
    for r in results:
        if r.error:
            tier_counts['UNCLASSIFIED'] += 1
        else:
            tier_counts[r.tier] += 1
    
    print("\n" + "="*50)
    print("PROCESSING COMPLETE")
    print("="*50)
    print(f"Total companies: {len(results)}")
    print(f"  Tier 1 (High):    {tier_counts[1]:>4} ({tier_counts[1]/len(results)*100:.1f}%)")
    print(f"  Tier 2 (Medium):  {tier_counts[2]:>4} ({tier_counts[2]/len(results)*100:.1f}%)")
    print(f"  Tier 3 (Low):     {tier_counts[3]:>4} ({tier_counts[3]/len(results)*100:.1f}%)")
    print(f"  Unclassified:     {tier_counts['UNCLASSIFIED']:>4} ({tier_counts['UNCLASSIFIED']/len(results)*100:.1f}%)")
    print(f"\nResults saved to: {output_file}")
    
    # Estimate cost
    avg_tokens_per_request = 800  # Rough estimate
    total_tokens = len(results) * avg_tokens_per_request
    estimated_cost = (total_tokens / 1_000_000) * 1.0  # $1 per 1M tokens
    print(f"Estimated cost: ${estimated_cost:.2f}")


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    if len(sys.argv) < 2:
        print("Lead Qualification Script")
        print("="*40)
        print("\nUsage:")
        print("  python lead_qualifier.py input.csv [output.csv]")
        print("\nArguments:")
        print("  input.csv   - Your Apollo export CSV")
        print("  output.csv  - Output file (default: input_qualified.csv)")
        print("\nSetup:")
        print("  1. Create .env file with: PERPLEXITY_API_KEY=your_key")
        print("  2. Get API key from: https://www.perplexity.ai/settings/api")
        print("  3. Create classification_prompt.txt in same directory")
        print("  4. Install deps: pip install aiohttp pandas python-dotenv tqdm")
        sys.exit(0)
    
    input_file = sys.argv[1]
    
    if not Path(input_file).exists():
        print(f"ERROR: Input file not found: {input_file}")
        sys.exit(1)
    
    if len(sys.argv) >= 3:
        output_file = sys.argv[2]
    else:
        # Generate output filename
        input_path = Path(input_file)
        output_file = str(input_path.parent / f"{input_path.stem}_qualified.csv")
    
    print("Lead Qualification Script")
    print("="*40)
    
    # Run async processor
    asyncio.run(process_companies(input_file, output_file))


if __name__ == "__main__":
    main()