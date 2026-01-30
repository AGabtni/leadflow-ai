"""
MAIN - Run the lead qualification filter on your companies
"""

import pandas as pd
from orchestrator import triage_batch

# Load companies
df = pd.read_csv('companies.csv')
companies = df.to_dict('records')

# Run filter
results = triage_batch(
    companies,
    pass_file="pass_and_unclear.csv",  # Companies needing LLM processing
    reject_file="rejected.csv"          # Companies to skip
)

# Summary
print(f"Companies for LLM research: {len(results['pass']) + len(results['unclear'])}")
print(f"Companies skipped: {len(results['reject'])}")