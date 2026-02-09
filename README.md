# Lead Classifier — 2 Phase System

## What it does

**Phase 1** (`phase1_classify.py`) — Classifies leads using Apollo fields only. No API calls. Free.
- TIER 2: Funded within 12 months (any amount), funded 12-24 months ($2M+), or revenue $1M+
- TIER 3: No website
- INCONCLUSIVE: Everything else → send to Phase 2

**Phase 2** (`phase2_classify.py`) — Classifies INCONCLUSIVE leads using Perplexity web search.
- Visits the website, searches for growth signals
- Outputs TIER 2 or TIER 3

## Setup

```
pip install aiohttp pandas python-dotenv tqdm openai
```

Create a `.env` file in the same directory:
```
PERPLEXITY_API_KEY=your_key_here
```

## Usage

```bash
# Step 1: Run Phase 1 on your filtered Apollo export
python phase1_classify.py input.csv

# Step 2: Review the output (input_phase1.csv)
# Check TIER 2 and TIER 3 classifications look right

# Step 3: Feed Phase 1 output directly into Phase 2
# It will automatically skip already-classified rows and only process INCONCLUSIVE
python phase2_classify.py input_phase1.csv

# Done. Output has all leads classified as TIER 2 or TIER 3.
```

## Required CSV columns

- `Website` (required)
- `Company Name` (required for Phase 2)
- `Annual Revenue` (optional, used by Phase 1)
- `Latest Funding Amount` (optional, used by Phase 1)
- `Last Raised At` (optional, used by Phase 1)
- `# Employees` (optional, context only)
- `Country` (optional, context only)

## File structure

```
lead_classifier/
├── phase1_classify.py          # Phase 1 script
├── phase2_classify.py          # Phase 2 script
├── prompts/
│   └── phase2_prompt.txt       # Perplexity prompt
├── .env                        # Your API keys (create this)
└── README.md
```
