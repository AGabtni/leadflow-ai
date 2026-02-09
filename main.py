"""
MAIN - Entry point for lead qualification pipeline

Usage:
    python main.py                      # Run full pipeline with LLM triage
    python main.py --input companies.csv # Specify input file
"""

import pandas as pd
import argparse
from orchestrator import run_pipeline


def main():
    parser = argparse.ArgumentParser(description='Lead Qualification Pipeline')
    parser.add_argument('--input', type=str, default='companies.csv',
                        help='Input CSV file (default: companies.csv)')
    parser.add_argument('--rate-limit-scrape', type=float, default=0.5,
                        help='Seconds between scrape requests (default: 0.5)')
    parser.add_argument('--rate-limit-llm', type=float, default=0.5,
                        help='Seconds between LLM API calls (default: 0.5)')
    
    args = parser.parse_args()
    
    # Load companies
    print(f"Loading companies from: {args.input}")
        
    # Run pipeline
    print("\nMode: Full pipeline with LLM triage")
    print("Output: final_pass.txt, rejected.txt, manual_review.txt")
    
    results = run_pipeline(
        input_file=args.input,
        run_llm_triage=True,
        rate_limit_scrape=args.rate_limit_scrape,
        rate_limit_llm=args.rate_limit_llm
    )
    return results


if __name__ == "__main__":
    main()