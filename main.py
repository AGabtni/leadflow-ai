"""
MAIN - Run the lead qualification pipeline
"""

import pandas as pd
from orchestrator import run_pipeline
from llm_triage import test_triage

# Load companies
df = pd.read_csv('companies.csv')
companies = df.to_dict('records')

# Run pipeline
results = run_pipeline(
    companies,
    run_llm_triage=True,      # Set False to skip LLM triage
    rate_limit_scrape=0.5,    # Seconds between scrape requests
    rate_limit_llm=0.5        # Seconds between LLM API calls
)

'''
test_triage("CommonPlaces", "commonplaces.com")
test_triage("hyperglade","www.hyperglade.com")
test_triage("goopter","https://www.goopter.com")
'''