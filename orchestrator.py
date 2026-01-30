"""
ORCHESTRATOR - Runs programmatic filter on batch of companies
Outputs two CSV files:
1. pass_and_unclear.csv - Companies that need LLM processing
2. rejected.csv - Companies to skip
"""

import pandas as pd
from typing import List, Dict
import time
from programmatic_filter import programmatic_filter


def triage_batch(companies: List[Dict], 
                 pass_file: str = "pass_and_unclear.csv",
                 reject_file: str = "rejected.csv") -> Dict:
    """
    Process a batch of companies through the programmatic filter
    
    Args:
        companies: List of dicts with 'Company Name' and 'Website' keys
        pass_file: Output CSV for PASS and UNCLEAR companies
        reject_file: Output CSV for REJECT companies
    
    Returns:
        Dict with 'pass', 'unclear', 'reject' lists and timing info
    """
    
    print(f"\n{'='*70}")
    print(f"PROGRAMMATIC FILTER - Processing {len(companies)} companies")
    print(f"{'='*70}\n")
    
    results = []
    start_time = time.time()
    
    for i, company in enumerate(companies, 1):
        name = company.get('Company Name', company.get('name', 'Unknown'))
        domain = company.get('Website', company.get('domain', ''))
        
        print(f"[{i:3}/{len(companies)}] {str(name)[:40]:40}", end='')
        
        result = programmatic_filter(name, domain)
        result['company_name'] = name
        result['domain'] = domain
        results.append(result)
        
        decision = result['decision']
        if decision == 'REJECT':
            print(f" ❌ REJECT")
        elif decision == 'PASS':
            print(f" ✅ PASS")
        else:
            print(f" ❓ UNCLEAR")
        
        time.sleep(0.5)  # Rate limiting
    
    elapsed_time = time.time() - start_time
    
    # Split results
    pass_results = [r for r in results if r['decision'] == 'PASS']
    unclear_results = [r for r in results if r['decision'] == 'UNCLEAR']
    reject_results = [r for r in results if r['decision'] == 'REJECT']
    
    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  ✅ PASS:    {len(pass_results):3} ({len(pass_results)/len(companies)*100:.0f}%)")
    print(f"  ❓ UNCLEAR: {len(unclear_results):3} ({len(unclear_results)/len(companies)*100:.0f}%)")
    print(f"  ❌ REJECT:  {len(reject_results):3} ({len(reject_results)/len(companies)*100:.0f}%)")
    print(f"\n  Execution time:")
    print(f"      └─ Total:           {elapsed_time:.1f}s")
    print(f"      └─ Avg per company: {elapsed_time/len(companies):.2f}s")
    
    # Save PASS + UNCLEAR to one file
    pass_unclear = pass_results + unclear_results
    if pass_unclear:
        df_pass = pd.DataFrame([{
            'company_name': r['company_name'],
            'domain': r['domain'],
            'decision': r['decision'],
            'confidence': r['confidence'],
            'reason': r['reason'],
        } for r in pass_unclear])
        df_pass.to_csv(pass_file, index=False)
        print(f"\n  PASS + UNCLEAR saved to: {pass_file} ({len(pass_unclear)} companies)")
    
    # Save REJECT to separate file
    if reject_results:
        df_reject = pd.DataFrame([{
            'company_name': r['company_name'],
            'domain': r['domain'],
            'decision': r['decision'],
            'confidence': r['confidence'],
            'reason': r['reason'],
        } for r in reject_results])
        df_reject.to_csv(reject_file, index=False)
        print(f"  REJECT saved to: {reject_file} ({len(reject_results)} companies)")
    
    print(f"{'='*70}\n")
    
    return {
        'pass': pass_results,
        'unclear': unclear_results,
        'reject': reject_results,
        'total_time': elapsed_time,
        'avg_time': elapsed_time / len(companies) if companies else 0
    }


if __name__ == "__main__":
    # Example usage
    df = pd.read_csv('companies.csv')
    companies = df.to_dict('records')
    
    results = triage_batch(
        companies,
        pass_file="pass_and_unclear.csv",
        reject_file="rejected.csv"
    )
    
    print(f"Ready for LLM research: {len(results['pass'])} PASS + {len(results['unclear'])} UNCLEAR")