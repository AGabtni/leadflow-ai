"""
ORCHESTRATOR - Full lead qualification pipeline
Stage 0: Country filter → Auto-reject non-allowed countries
Stage 1: Programmatic filter → PASS / REJECT / UNCLEAR
Stage 2: LLM triage on UNCLEAR → PASS / REJECT / MANUAL_REVIEW
"""

import pandas as pd
from typing import Dict
import time
import os
import json
from programmatic_filter import programmatic_filter
from llm_triage import llm_triage


def load_allowed_countries(config_file: str = 'allowed_countries.json') -> list:
    """Load allowed countries from JSON config file."""
    try:
        with open(config_file, 'r') as f:
            config = json.load(f)
            return config.get('allowed_countries', [])
    except FileNotFoundError:
        print(f"⚠️  Warning: {config_file} not found, using defaults")
        return ["United States", "Australia", "United Kingdom", "Canada"]
    except Exception as e:
        print(f"⚠️  Error loading {config_file}: {e}, using defaults")
        return ["United States", "Australia", "United Kingdom", "Canada"]


def run_pipeline(input_file: str = None,
                 run_llm_triage: bool = True,
                 rate_limit_scrape: float = 0.5,
                 rate_limit_llm: float = 0.5) -> Dict:
    """
    Run the full lead qualification pipeline
    
    Args:
        companies: List of dicts with 'Company Name' and 'Website' keys
        input_file: Path to original input file (xlsx or csv) for updating
        run_llm_triage: Whether to run LLM triage on UNCLEAR companies
        rate_limit_scrape: Seconds between scrape requests
        rate_limit_llm: Seconds between LLM API calls
    
    Returns:
        Dict with 'pass', 'reject', 'manual_review' lists and timing info
    """
    
    total_start_time = time.time()
    
    # CREATE OUTPUT FOLDER
    os.makedirs('output', exist_ok=True)
    
    # LOAD ALLOWED COUNTRIES
    allowed_countries = load_allowed_countries()
    print(f"\n📍 Allowed countries: {', '.join(allowed_countries)}")
    
    # READ INPUT FILE
    df = pd.read_csv(input_file)
    companies = df.to_dict('records')
    
    # ==================== STAGE 0: COUNTRY FILTER ====================
    print(f"\n{'='*70}")
    print(f"STAGE 0: COUNTRY FILTER - {len(companies)} companies")
    print(f"{'='*70}\n")
    
    stage0_pass = []
    stage0_reject = []
    stage0_start = time.time()
    
    for i, company in enumerate(companies, 1):
        name = company.get('Company Name', company.get('name', 'Unknown'))
        country = company.get('Company Country', company.get('country', ''))
        
        print(f"[{i:3}/{len(companies)}] {str(name)[:40]:40} [{country}]", end='')
        print(f" (checking country: {country})", end='')

        # Check if country is in allowed list (case-insensitive partial match)
        country_allowed = False
        if country:
            country_lower = str(country).lower()
            for allowed in allowed_countries:
                if allowed.lower() in country_lower or country_lower in allowed.lower():
                    country_allowed = True
                    break
        
        if country_allowed:
            stage0_pass.append(company)
            print(f" ✅ ALLOWED")
        else:
            stage0_reject.append({
                'company_name': name,
                'domain': company.get('Website', company.get('domain', '')),
                'decision': 'REJECT',
                'reason': f'Country not allowed: {country}'
            })
            print(f" ❌ COUNTRY REJECTED")
    
    stage0_time = time.time() - stage0_start
    
    # Stage 0 summary
    print(f"\n{'='*70}")
    print("STAGE 0 SUMMARY")
    print(f"{'='*70}")
    print(f"  ✅ ALLOWED:     {len(stage0_pass):3} ({len(stage0_pass)/len(companies)*100:.0f}%)")
    print(f"  ❌ REJECTED:    {len(stage0_reject):3} ({len(stage0_reject)/len(companies)*100:.0f}%)")
    print(f"{'='*70}")
    
    # Continue with allowed companies only
    companies = stage0_pass
    
    # ==================== STAGE 1: PROGRAMMATIC FILTER ====================
    print(f"\n{'='*70}")
    print(f"STAGE 1: PROGRAMMATIC FILTER - {len(companies)} companies")
    print(f"{'='*70}\n")
    
    stage1_results = []
    stage1_start = time.time()
    
    for i, company in enumerate(companies, 1):
        name = company.get('Company Name', company.get('name', 'Unknown'))
        domain = company.get('Website', company.get('domain', ''))
        
        print(f"[{i:3}/{len(companies)}] {str(name)[:40]:40}", end='')
        
        result = programmatic_filter(name, domain)
        result['company_name'] = name
        result['domain'] = domain
        stage1_results.append(result)
        
        decision = result['decision']
        if decision == 'REJECT':
            print(f" ❌ REJECT")
        elif decision == 'PASS':
            print(f" ✅ PASS")
        else:
            print(f" ❓ UNCLEAR")
        
        time.sleep(rate_limit_scrape)
    
    stage1_time = time.time() - stage1_start
    
    # Split stage 1 results
    stage1_pass = [r for r in stage1_results if r['decision'] == 'PASS']
    stage1_unclear = [r for r in stage1_results if r['decision'] == 'UNCLEAR']
    stage1_reject = [r for r in stage1_results if r['decision'] == 'REJECT']
    
    # Stage 1 summary
    print(f"\n{'='*70}")
    print("STAGE 1 SUMMARY")
    print(f"{'='*70}")
    print(f"  ✅ PASS:    {len(stage1_pass):3} ({len(stage1_pass)/len(companies)*100:.0f}%)")
    print(f"  ❓ UNCLEAR: {len(stage1_unclear):3} ({len(stage1_unclear)/len(companies)*100:.0f}%)")
    print(f"  ❌ REJECT:  {len(stage1_reject):3} ({len(stage1_reject)/len(companies)*100:.0f}%)")
    print(f"\n  Execution time:")
    print(f"      └─ Total:           {stage1_time:.1f}s")
    print(f"      └─ Avg per company: {stage1_time/len(companies):.2f}s")
    
    # ==================== STAGE 2: LLM TRIAGE ====================
    stage2_pass = []
    stage2_reject = []
    stage2_manual = []
    stage2_time = 0
    
    if run_llm_triage and stage1_unclear:
        print(f"\n{'='*70}")
        print(f"STAGE 2: LLM TRIAGE - {len(stage1_unclear)} UNCLEAR companies")
        print(f"{'='*70}\n")
        
        stage2_start = time.time()
        
        for i, company in enumerate(stage1_unclear, 1):
            name = company.get('company_name', 'Unknown')
            domain = company.get('domain', '')
            
            print(f"[{i:3}/{len(stage1_unclear)}] {str(name)[:40]:40}", end='')
            
            result = llm_triage(name, domain)
            
            if result['decision'] == 'PASS':
                stage2_pass.append(result)
                print(f" ✅ PASS - {result['reason'][:35]}")
            elif result['decision'] == 'MANUAL_REVIEW':
                stage2_manual.append(result)
                print(f" ⚠️  MANUAL - {result['reason'][:35]}")
            else:
                stage2_reject.append(result)
                print(f" ❌ REJECT - {result['reason'][:35]}")
            
            time.sleep(rate_limit_llm)
        
        stage2_time = time.time() - stage2_start
        
        # Stage 2 summary
        print(f"\n{'='*70}")
        print("STAGE 2 SUMMARY")
        print(f"{'='*70}")
        print(f"  ✅ PASS:          {len(stage2_pass):3} ({len(stage2_pass)/len(stage1_unclear)*100:.0f}%)")
        print(f"  ❌ REJECT:        {len(stage2_reject):3} ({len(stage2_reject)/len(stage1_unclear)*100:.0f}%)")
        print(f"  ⚠️  MANUAL_REVIEW: {len(stage2_manual):3} ({len(stage2_manual)/len(stage1_unclear)*100:.0f}%)")
        print(f"\n  Execution time:")
        print(f"      └─ Total:           {stage2_time:.1f}s")
        print(f"      └─ Avg per company: {stage2_time/len(stage1_unclear):.2f}s")
    
    # ==================== FINAL RESULTS ====================
    total_time = time.time() - total_start_time
    
    # Include Stage 0 country rejections
    final_pass = stage1_pass + stage2_pass
    final_reject = stage0_reject + stage1_reject + stage2_reject
    final_manual = stage2_manual
    
    # Calculate percentages based on original total
    original_total = len(stage0_pass) + len(stage0_reject)
    
    print(f"\n{'='*70}")
    print("FINAL RESULTS")
    print(f"{'='*70}")
    print(f"  Total companies:      {original_total}")
    print(f"  ")
    print(f"  ✅ FINAL PASS:        {len(final_pass):3} ({len(final_pass)/original_total*100:.0f}%)")
    print(f"  ❌ FINAL REJECT:      {len(final_reject):3} ({len(final_reject)/original_total*100:.0f}%)")
    if final_manual:
        print(f"  ⚠️  MANUAL REVIEW:    {len(final_manual):3} ({len(final_manual)/original_total*100:.0f}%)")
    print(f"\n  Total execution time:")
    print(f"      └─ Stage 0 (country):     {stage0_time:.1f}s")
    print(f"      └─ Stage 1 (filter):      {stage1_time:.1f}s")
    print(f"      └─ Stage 2 (LLM):         {stage2_time:.1f}s")
    print(f"      └─ Total:                 {total_time:.1f}s")
    print(f"{'='*70}")
    
    # ==================== SAVE FILES ====================
    
    # TXT files with company name -> reason format
    if final_pass:
        with open('output/final_pass.txt', 'w', encoding='utf-8') as f:
            for r in final_pass:
                f.write(f"{r.get('company_name', '')} -> reason: {r.get('reason', '')}\n")
        print(f"\n✅ Saved: output/final_pass.txt ({len(final_pass)} companies)")
        
    if final_reject:
        with open('output/rejected.txt', 'w', encoding='utf-8') as f:
            for r in final_reject:
                f.write(f"{r.get('company_name', '')} -> reason: {r.get('reason', '')}\n")
        print(f"❌ Saved: output/rejected.txt ({len(final_reject)} companies)")
            
    if final_manual:
        with open('output/manual_review.txt', 'w', encoding='utf-8') as f:
            for r in final_manual:
                f.write(f"{r.get('company_name', '')} -> reason: {r.get('reason', '')}\n")
        print(f"⚠️  Saved: output/manual_review.txt ({len(final_manual)} companies)")
            
    # Create lookup dict for decisions
    decisions = {}
    for r in final_pass:
        decisions[r.get('company_name', '')] = 'PASS'
    for r in final_manual:
        decisions[r.get('company_name', '')] = 'MANUAL_REVIEW'
    for r in final_reject:
        decisions[r.get('company_name', '')] = 'REJECT'
    
    # Load original data and update
    if input_file:
        if input_file.endswith('.xlsx'):
            df_original = pd.read_excel(input_file)
        else:
            df_original = pd.read_csv(input_file)
        
        # Update Qualify Contact column
        df_original['Qualify Contact'] = df_original['Company Name'].map(decisions)
        
        # Remove rejects - keep only PASS and MANUAL_REVIEW
        df_filtered = df_original[df_original['Qualify Contact'].isin(['PASS', 'MANUAL_REVIEW'])]
        
        # Remove the Qualify Contact column before saving
        df_filtered = df_filtered.drop(columns=['Qualify Contact'])
        
        # Generate output filename based on input filename
        input_basename = os.path.splitext(os.path.basename(input_file))[0]
        output_file = f'output/{input_basename}_filtered.xlsx'
        
        # Save updated Excel
        df_filtered.to_excel(output_file, index=False)
        print(f"📊 Saved: {output_file} ({len(df_filtered)} companies - rejects removed)")
    
    return {
        'pass': final_pass,
        'reject': final_reject,
        'manual_review': final_manual,
        'stage1_time': stage1_time,
        'stage2_time': stage2_time,
        'total_time': total_time
    }


if __name__ == "__main__":
    input_file = 'companies.xlsx'  # or 'companies.csv'
    
    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        df = pd.read_csv(input_file)
    
    companies = df.to_dict('records')
    
    results = run_pipeline(companies, input_file=input_file, run_llm_triage=True, run_web_search_triage=False)