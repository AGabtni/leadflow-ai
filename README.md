# Lead Qualification Automation

Automatically classify companies into Tier 1/2/3 using Perplexity AI's web search capabilities.

## Quick Start (Windows)

### 1. Install Python
If you don't have Python installed:
- Download from https://www.python.org/downloads/
- During install, check "Add Python to PATH"

### 2. Set Up the Project

Open Command Prompt (or PowerShell) and run:

```cmd
cd path\to\lead_qualifier

# Create virtual environment (recommended)
python -m venv venv
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Get Your Perplexity API Key

1. Go to https://www.perplexity.ai/settings/api
2. Sign up / Log in
3. Click "Generate" to create an API key
4. Copy the key (starts with `pplx-`)

### 4. Configure API Key

Create a file named `.env` in the project folder:

```
PERPLEXITY_API_KEY=pplx-your-actual-key-here
```

Or copy the example:
```cmd
copy .env.example .env
```
Then edit `.env` with your key.

### 5. Run the Script

```cmd
# Basic usage
python lead_qualifier.py your_apollo_export.csv

# Specify output file
python lead_qualifier.py input.csv output.csv

# Test with sample data
python lead_qualifier.py sample_input.csv
```

## How It Works

```
Input CSV (Apollo) ──► Script ──► Perplexity API ──► Output CSV
                          │              │
                          │              ▼
                          │       Web searches:
                          │       • Company website
                          │       • LinkedIn page
                          │       • Careers/jobs page
                          │              │
                          │              ▼
                          │       AI Classification
                          │       based on tier patterns
                          │              │
                          ▼              ▼
                    Results with Tier + Reasons
```

## Tier Classification

**Tier 1 (High Priority):**
- Actively hiring
- 31-50 employees
- Growth/scaling language
- 5-15 years old
- Inc. 5000 or capacity constraints

**Tier 2 (Medium Priority):**
- Mixed signals
- Expansion mentions but no job postings
- "Partner" + "selective" language
- Referral-heavy

**Tier 3 (Low Priority):**
- No hiring + stable operations
- 20+ years old
- Government/nonprofit focus
- Strong inbound already

## Input/Output Format

**Input columns (from Apollo):**
- First Name, Last Name, Title
- Company Name ✓ (required)
- Email
- \# Employees ✓ (required)
- Person Linkedin Url
- Website ✓ (required)
- Country

**Output adds:**
- `Tier` - "TIER 1", "TIER 2", "TIER 3", or "UNCLASSIFIED"
- `Why` - Bullet points explaining the classification

## Configuration

Edit these values in `lead_qualifier.py` if needed:

```python
REQUESTS_PER_MINUTE = 50   # API rate limit
BATCH_SIZE = 10            # Concurrent requests
MODEL = "sonar"            # or "sonar-pro" for better quality
```

## Cost Estimate

With Perplexity Sonar at ~$1/1M tokens:
- 500 companies ≈ $0.40
- 1000 companies ≈ $0.80

The script shows estimated cost after completion.

## Troubleshooting

**"PERPLEXITY_API_KEY not found"**
- Make sure `.env` file exists in the same folder as the script
- Check there are no spaces around the `=` sign

**"Rate limited" errors**
- Lower `REQUESTS_PER_MINUTE` to 30
- The script auto-retries with backoff

**"Missing required columns"**
- Check your CSV has columns: `Company Name`, `Website`, `# Employees`
- Column names are case-sensitive

**Unicode errors**
- Save your CSV as UTF-8 encoding
- The script tries latin-1 as fallback

## Resuming Failed Runs

The script saves progress every 50 companies. If it crashes:
1. Check the output file for already-processed companies
2. Remove processed rows from input CSV
3. Run again with the remaining rows
4. Manually combine the output files

## Advanced: Customizing Tier Patterns

Edit the `CLASSIFICATION_PROMPT` in `lead_qualifier.py` to adjust:
- Tier criteria
- What signals to look for
- Output format
