# B2B Lead Generation Pipeline — Dev Agency Prospecting

An end-to-end AI-powered pipeline that identifies, qualifies, and enriches **dev/web/software agencies** from raw Apollo exports for cold outreach campaigns. Filters out SaaS products, non-dev firms, and non-target countries, then classifies agencies into tiers based on hiring activity and growth signals, and outputs campaign-ready CSVs for tools like Instantly.

Processes **1,000+ leads** through 4 automated stages — from raw company lists to tier-segmented, niche-tagged agency lists ready for personalized email campaigns — at roughly **$2.50 per 1,000 leads**.

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                        B2B LEAD GENERATION PIPELINE                     │
│                                                                         │
│  Apollo Export (CSV/XLSX)                                               │
│         │                                                               │
│         ▼                                                               │
│  ┌─────────────┐   Country filter + website scraping + LLM triage       │
│  │ LEADS_FILTER │──► Keeps dev agencies, rejects SaaS/non-dev/wrong     │
│  └──────┬──────┘   country. Output: PASS / REJECT / MANUAL_REVIEW      │
│         │                                                               │
│         ▼                                                               │
│  ┌──────────────────┐  Phase 1: Field-based (revenue, funding)          │
│  │ LEADS_QUALIFIER   │  Phase 2: Perplexity web research                │
│  └──────┬───────────┘  Output: TIER 1 / TIER 2 / TIER 3               │
│         │                                                               │
│         ▼                                                               │
│  ┌──────────────┐   Tier 1: Perplexity deep enrichment                  │
│  │ LEADS_ENRICHER│   Tier 2: GPT keyword analysis → niche split         │
│  └──────┬───────┘   Tier 3: Lightweight niche tagging                   │
│         │           Output: niche CSVs with tech_stack + niche          │
│         ▼                                                               │
│  ┌──────────────┐                                                       │
│  │ LEADS_CLEANER │──► Merge tiers + detect cross-tier duplicates        │
│  └──────────────┘   Output: TIER_1.xlsx, TIER_2.xlsx, DUPLICATES.xlsx  │
│                                                                         │
│         ▼                                                               │
│    Upload to Instantly (6 campaigns by tier + niche)                    │
└──────────────────────────────────────────────────────────────────────────┘
```

## Tech Stack

| Technology | Usage |
|---|---|
| Python 3.10+ | Core language |
| OpenAI GPT-4o-mini | LLM triage, agency verification, keyword extraction |
| Perplexity API (sonar) | Web research for tier classification & enrichment |
| CloudScraper | Cloudflare-bypass web scraping |
| BeautifulSoup4 | HTML parsing |
| Pandas | Data wrangling (CSV/XLSX) |
| aiohttp | Async HTTP requests with rate limiting |
| tqdm | Progress bars |

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/YOUR_USERNAME/lead-autopilot.git
cd lead-autopilot

# Create a virtual environment
python -m venv venv
source venv/bin/activate   # Linux/Mac
venv\Scripts\activate      # Windows

# Install all dependencies
pip install -r requirements.txt
```

### 2. Configure API keys

Copy the example and fill in your keys:

```bash
cp .env.example .env
```

Then edit `.env` with your API keys:

```env
OPENAI_API_KEY=sk-proj-xxxxx
PERPLEXITY_API_KEY=pplx-xxxxx
```

| Key | Where to get it | Used by |
|---|---|---|
| `OPENAI_API_KEY` | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | Filter (LLM triage), Qualifier (Phase 1), Enricher (Tier 2 & 3) |
| `PERPLEXITY_API_KEY` | [perplexity.ai/settings/api](https://www.perplexity.ai/settings/api) | Qualifier (Phase 2), Enricher (Tier 1) |

### 3. Run the pipeline

```bash
# Step 1 — Filter out non-agencies and wrong countries
cd leads_filter
python main.py --input companies.csv

# Step 2 — Classify into tiers
cd ../leads_qualifier
python phase1_classify.py ../leads_filter/output/companies_filtered.xlsx phase1_output.csv
python phase2_classify.py phase1_output.csv phase2_output.csv

# Step 3 — Enrich with niche + tech_stack
cd ../leads_enricher
python enrich.py tier1 ../leads_qualifier/phase2_output.csv output/
python enrich.py tier2 ../leads_qualifier/phase2_output.csv output/
python enrich.py tier3 ../leads_qualifier/phase2_output.csv output/

# Step 4 — Merge and deduplicate
cd ../leads_cleaner
python leads_merger.py
```

---

## Module Details

### 1. `leads_filter/` — Agency Detection & Country Filtering

Identifies dev/web/software agencies and removes everything else — SaaS products, staffing firms, non-dev consultancies, and companies outside target countries — through a 3-stage pipeline.

**Stages:**

| Stage | Method | Cost | What it does |
|---|---|---|---|
| 0 — Country Filter | Rule-based | Free | Rejects companies outside allowed countries (US, AU, UK, CA by default) |
| 1 — Programmatic Filter | CloudScraper + signal matching | Free | Scrapes homepage/about page, matches against 150+ agency and product signals |
| 2 — LLM Triage | OpenAI GPT-4o-mini | ~$0.30/1K | Classifies UNCLEAR cases — garbled sites go to MANUAL_REVIEW, not auto-reject |

**Signal matching (Stage 1):** Each company is scored against curated signal lists:
- **Pass signals** (40+): "custom development", "staff augmentation", "dedicated team", "portfolio", "client work"
- **Reject signals** (150+): "sign up free", "pricing plans", "saas platform", "blockchain", "start free trial"
- **Non-dev services**: payroll, recruiting, accounting → auto-reject

**Input:** CSV/XLSX with `Company Name` and `Website` columns (Apollo export)

**Output:**
```
output/
├── final_pass.txt       # Agencies that passed all stages
├── rejected.txt         # Companies that failed (with reasons)
└── manual_review.txt    # Unclear cases for human review
```

**Usage:**
```bash
python main.py --input companies.csv
python main.py --input companies.csv --rate-limit-scrape 1.0 --rate-limit-llm 0.5
```

**Configuration:** Edit `allowed_countries.json` to change target countries:
```json
{
  "allowed_countries": ["United States", "Australia", "United Kingdom", "Canada"]
}
```

---

### 2. `leads_qualifier/` — Tier Classification (Phase 1 + Phase 2)

Classifies verified dev agencies into **Tier 1** (actively hiring devs), **Tier 2** (growth signals), or **Tier 3** (low confidence) using two phases.

#### Phase 1 — Field-Based Classification

Uses Apollo export fields with no API calls (optional GPT verification).

| Condition | Classification |
|---|---|
| No website | Tier 3 |
| Funded ≤12 months ago (any amount) | Tier 2 |
| Funded 12–24 months ago + $2M+ | Tier 2 |
| Annual revenue ≥ $1M | Tier 2 |
| Everything else | INCONCLUSIVE → goes to Phase 2 |

For Tier 2 companies, an optional GPT check re-verifies they're actually dev agencies (not SaaS products, HR firms, staffing companies, etc.) and downgrades non-agencies to Tier 3.

```bash
python phase1_classify.py input.csv output_phase1.csv
```

#### Phase 2 — Web Research Classification

Processes only INCONCLUSIVE rows from Phase 1 using **Perplexity API** web search.

**Classification hierarchy:**
1. **Tier 3 red flags** (auto-reject): dissolved company, fake address, budget pricing (<$25/hr), Upwork/Fiverr as primary presence
2. **Job posting analysis** (highest priority):
   - 3+ relevant dev jobs → **Tier 1**
   - 1–2 jobs + growth boosters → **Tier 1**
   - 0 jobs + professional signals → **Tier 2**
3. **Boosters** that can push 1–2 jobs to Tier 1: 31–50 employees, Inc 5000 awards, founded ≤2020, growth language on site

Job filtering: counts relevant dev roles (Developer, Designer, QA, PM, DevOps). Excludes internal IT (Help Desk, Network Admin) — only agencies actively hiring for client-facing dev work qualify as Tier 1.

```bash
python phase2_classify.py phase1_output.csv phase2_output.csv
```

**Rate limiting:** 50 req/min (Perplexity quota), 3 retries with exponential backoff, checkpoints every 50 companies.

---

### 3. `leads_enricher/` — Niche Tagging & Tech Stack Extraction

Adds personalized email merge fields (`niche`, `tech_stack`) to qualified agencies and splits them into niche-specific CSVs ready for Instantly upload. Each agency is categorized by their development specialty.

| Tier | Method | Output |
|---|---|---|
| Tier 1 | Perplexity web search | `tier1_instantly.csv` — single file with niche, tech_stack, open_role |
| Tier 2 | GPT keyword analysis | Split into `tier2_ecommerce.csv`, `tier2_mobile.csv`, `tier2_marketing.csv`, `tier2_general.csv` |
| Tier 3 | Lightweight GPT | `tier3_instantly.csv` — niche only (for nurture sequences) |

**Niche categories:**
| Niche | Signals |
|---|---|
| ecommerce | Shopify, Magento, BigCommerce, WooCommerce, "online store" |
| mobile | iOS, Android, React Native, Flutter, Swift, Kotlin |
| marketing | SEO, PPC, Google Ads, "digital marketing agency" |
| general | Web development, custom software, full-stack, multiple services |

**Tech stack extraction:** Prioritizes client-facing frameworks (React, Laravel, Shopify Plus, Next.js, Vue.js, .NET, etc.). Blocklists infrastructure (AWS, Docker, Kubernetes) and analytics tools (Google Analytics, Mixpanel) to keep merge fields relevant.

```bash
python enrich.py tier1 classified_leads.csv output/
python enrich.py tier2 classified_leads.csv output/
python enrich.py tier3 classified_leads.csv output/
```

**Post-enrichment cleanup** for garbage tech_stack values in tier2_general:
```bash
python inputs/instantly_ready/cleanup_general.py output/tier2_general.csv
```

---

### 4. `leads_cleaner/` — Merge & Duplicate Detection

Merges all tier files and detects companies appearing across multiple tiers.

```bash
python leads_merger.py
# Prompts for input/output folder paths interactively
```

**Output:**
```
output/
├── TIER_1.xlsx
├── TIER_2.xlsx
├── TIER_3.xlsx
├── UNCLASSIFIED.xlsx
└── DUPLICATES.xlsx    # Companies found in multiple tiers
```

Use `DUPLICATES.xlsx` to resolve conflicts — keep the highest tier, remove or suppress duplicates in lower-tier campaigns.

---

## Pipeline Example (1,000 leads)

```
1,000 Apollo leads
    │
    ▼ FILTER
    ├── 135 PASS
    ├── 360 REJECT
    └──   5 MANUAL_REVIEW
    │
    ▼ QUALIFY (135 leads)
    ├──  60 TIER 1 (actively hiring)
    ├──  55 TIER 2 (growth signals)
    └──  20 TIER 3 (low confidence)
    │
    ▼ ENRICH
    ├── tier1_instantly.csv      →  55 rows (5 flagged as non-agencies)
    ├── tier2_ecommerce.csv      →  12 rows
    ├── tier2_mobile.csv         →   8 rows
    ├── tier2_marketing.csv      →  15 rows
    ├── tier2_general.csv        →  20 rows
    ├── tier3_instantly.csv      →  20 rows
    └── tier2_review.csv         →   3 rows (manual QA needed)
    │
    ▼ UPLOAD TO INSTANTLY
    6 campaigns, each with niche-specific copy and sequences
```

## Cost Estimates

| Module | API | Cost per 1,000 leads |
|---|---|---|
| Filter (LLM triage on ~10% unclear) | OpenAI GPT-4o-mini | ~$0.30 |
| Qualifier Phase 1 (GPT agency check) | OpenAI GPT-4o-mini | ~$0.30 |
| Qualifier Phase 2 (web research) | Perplexity sonar | ~$1.00 |
| Enricher Tier 1 (web search) | Perplexity sonar | ~$0.60 |
| Enricher Tier 2/3 (keyword extraction) | OpenAI GPT-4o-mini | ~$0.30 |
| **Total** | | **~$2.50** |

## Input Format

The pipeline expects Apollo-style CSV/XLSX exports (typically dev agency lists sourced via Apollo filters) with these columns:

| Column | Required by | Notes |
|---|---|---|
| `Company Name` | Filter, Enricher | |
| `Website` | Filter, Qualifier, Enricher | Domain or full URL |
| `Company Country` / `Country` | Filter | For country allowlist |
| `Email` | Enricher | Contact email for Instantly |
| `First Name` | Enricher | For email personalization |
| `Annual Revenue` | Qualifier (Phase 1) | Optional — triggers Tier 2 if ≥$1M |
| `Latest Funding Amount` | Qualifier (Phase 1) | Optional — triggers Tier 2 for recent funding |
| `Last Raised At` | Qualifier (Phase 1) | Optional — date of last funding round |
| `# Employees` | Qualifier (Phase 2) | Optional — used as booster signal |
| `Keywords` | Enricher (Tier 2/3) | Apollo industry keywords |
| `Technologies` | Enricher (Tier 2/3) | Apollo tech stack data |

## Project Structure

```
├── leads_filter/                # Stage 1: Agency detection & country filtering
│   ├── main.py                  # Entry point
│   ├── orchestrator.py          # Pipeline orchestration
│   ├── programmatic_filter.py   # Rule-based signal matching (150+ signals)
│   ├── scraper.py               # CloudScraper with Cloudflare bypass
│   ├── llm_triage.py            # GPT-4o-mini for unclear cases
│   ├── extract_companies.py     # Utility: extract names/URLs from Excel
│   ├── allowed_countries.json   # Target country whitelist
│   └── requirements.txt
│
├── leads_qualifier/             # Stage 2: Tier classification
│   ├── phase1_classify.py       # Field-based: revenue, funding, employee count
│   ├── phase2_classify.py       # Perplexity web research for INCONCLUSIVE leads
│   ├── prompts/
│   │   ├── classification_prompt.txt   # Tier 1 detection prompt
│   │   └── phase2_prompt.txt           # Tier 2/3 classification prompt
│   └── requirements.txt
│
├── leads_enricher/              # Stage 3: Niche + tech stack enrichment
│   ├── enrich.py                # Main enrichment (tier1/tier2/tier3 modes)
│   ├── prompts/
│   │   ├── enrich_tier1_prompt.txt     # Perplexity web search prompt
│   │   └── enrich_tier2_prompt.txt     # GPT keyword extraction prompt
│   ├── inputs/instantly_ready/
│   │   └── cleanup_general.py          # Post-enrichment garbage cleanup
│   └── requirements.txt
│
├── leads_cleaner/               # Stage 4: Merge & deduplicate
│   └── leads_merger.py          # Merge tiers + detect cross-tier duplicates
│
├── .env.example                 # API key template
├── .gitignore
├── requirements.txt             # All dependencies (merged)
└── README.md
```

## License

This project is proprietary. All rights reserved.
