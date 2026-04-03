"""
LLM TRIAGE FOR UNCLEAR COMPANIES
Sends homepage text to GPT-4o-mini to classify as PASS or REJECT
"""

import openai
import time
import requests
from typing import Dict, List, Tuple
from programmatic_filter import extract_text_content
import os
from pathlib import Path
from dotenv import load_dotenv
from scraper import scrape_about_page, scrape_homepage,extract_text_content

#LOAD OPENAPI KEY
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY not set")

def llm_triage(company_name: str, domain: str, max_retries: int = 2) -> Dict:
    """
    Use GPT-4o-mini to classify an UNCLEAR company as PASS or REJECT
    
    Args:
        company_name: Company name
        domain: Website URL
        max_retries: Number of retries on API failure
    
    Returns:
        {
            'company_name': str,
            'domain': str,
            'decision': 'PASS' | 'REJECT',
            'reason': str,
            'error': str (if failed)
        }
    """
    
    # Scrape content with enhanced retries
    html, _ = scrape_homepage(domain)
    text = extract_text_content(html) if html else ""
    
    # Try about page if homepage is thin
    if len(text) < 200:
        about_html, _ = scrape_about_page(domain)
        if about_html:
            text += " " + extract_text_content(about_html)
    
    if not text or len(text) < 50:
        return {
            'company_name': company_name,
            'domain': domain,
            'decision': 'MANUAL_REVIEW',
            'reason': 'Could not scrape website content'
        }
    
    # Truncate to avoid token limits (keep first ~4000 chars)
    text = text[:4000]
    
    prompt = f"""Analyze this company's website text and determine if they are a good lead for selling B2B services.

COMPANY: {company_name}
WEBSITE: {domain}

WEBSITE TEXT:
{text}

CRITERIA FOR PASS:
- Dev/web/software agency that does client work
- Digital agency, creative agency, design studio
- Staff augmentation or dedicated team services
- Custom software development for clients
- Consultancy that builds software for clients

CRITERIA FOR REJECT:
- SaaS or product company (sells a platform/tool)
- Internal product team (not an agency)
- Non-dev services (marketing only, recruiting, payroll, legal)
- Investment/fintech platform
- No clear indication of what they do

Based on the website text, is this company a dev/web/software agency that does client work?

If the website text is garbled, corrupted, or unreadable, reply:
DECISION: UNREADABLE
REASON: Website text is corrupted/unreadable

Otherwise reply in this exact format:
DECISION: PASS or REJECT
REASON: One sentence explanation
"""

    client = openai.OpenAI()
    
    for attempt in range(max_retries + 1):
        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                max_tokens=150,
                messages=[{"role": "user", "content": prompt}]
            )
            
            result_text = response.choices[0].message.content.strip()
            
            # Parse response
            decision = "REJECT"  # default
            reason = "Could not parse LLM response"
            
            for line in result_text.split('\n'):
                if line.startswith('DECISION:'):
                    decision_text = line.replace('DECISION:', '').strip().upper()
                    if 'PASS' in decision_text:
                        decision = 'PASS'
                    else:
                        decision = 'REJECT'
                elif line.startswith('REASON:'):
                    reason = line.replace('REASON:', '').strip()
            
            # Check if LLM couldn't read the content (garbled/corrupted)
            garbled_keywords = ['garbled', 'corrupted', 'unreadable', 'gibberish', 'nonsensical']
            if decision == 'REJECT' and any(kw in reason.lower() for kw in garbled_keywords):
                decision = 'MANUAL_REVIEW'
                reason = f"Text extraction failed: {reason}"
            
            return {
                'company_name': company_name,
                'domain': domain,
                'decision': decision,
                'reason': reason
            }
            
        except Exception as e:
            if attempt < max_retries:
                time.sleep(2)
                continue
            return {
                'company_name': company_name,
                'domain': domain,
                'decision': 'REJECT',
                'reason': f'API error: {str(e)}',
                'error': str(e)
            }


def triage_batch(unclear_companies: List[Dict], 
                 output_file: str = "triage_results.csv",
                 rate_limit: float = 1.0) -> List[Dict]:
    """
    Process a batch of UNCLEAR companies through LLM triage
    
    Args:
        unclear_companies: List of dicts with 'company_name' and 'domain'
        output_file: CSV file to save results
        rate_limit: Seconds between API calls
    
    Returns:
        List of triage results
    """
    import pandas as pd
    
    results = []
    start_time = time.time()
    
    print(f"\n{'='*70}")
    print(f"LLM TRIAGE - Processing {len(unclear_companies)} UNCLEAR companies")
    print(f"{'='*70}\n")
    
    for i, company in enumerate(unclear_companies, 1):
        name = company.get('company_name', company.get('Company Name', 'Unknown'))
        domain = company.get('domain', company.get('Website', ''))
        
        print(f"[{i:3}/{len(unclear_companies)}] {str(name)[:40]:40}", end='')
        
        result = llm_triage(name, domain)
        results.append(result)
        
        if result['decision'] == 'PASS':
            print(f" ✅ PASS - {result['reason'][:40]}")
        elif result['decision'] == 'MANUAL_REVIEW':
            print(f" ⚠️  MANUAL - {result['reason'][:40]}")
        else:
            print(f" ❌ REJECT - {result['reason'][:40]}")
        
        if i < len(unclear_companies):
            time.sleep(rate_limit)
    
    elapsed_time = time.time() - start_time
    
    # Summary
    pass_results = [r for r in results if r['decision'] == 'PASS']
    reject_results = [r for r in results if r['decision'] == 'REJECT']
    manual_results = [r for r in results if r['decision'] == 'MANUAL_REVIEW']
    
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  ✅ PASS:          {len(pass_results):3} ({len(pass_results)/len(results)*100:.0f}%)")
    print(f"  ❌ REJECT:        {len(reject_results):3} ({len(reject_results)/len(results)*100:.0f}%)")
    print(f"  ⚠️  MANUAL_REVIEW: {len(manual_results):3} ({len(manual_results)/len(results)*100:.0f}%)")
    print(f"\n  Execution time:")
    print(f"      └─ Total:           {elapsed_time:.1f}s")
    print(f"      └─ Avg per company: {elapsed_time/len(results):.2f}s")
    
    # Save results
    if output_file:
        df = pd.DataFrame(results)
        df.to_csv(output_file, index=False)
        print(f"\n  Results saved to: {output_file}")
    
    return results


def test_triage(company_name: str, domain: str):
    """Test triage on a single company"""
    print(f"\n{'='*60}")
    print(f"Testing LLM Triage: {company_name}")
    print(f"Domain: {domain}")
    print(f"{'='*60}")
    
    result = llm_triage(company_name, domain)
    
    print(f"\nDecision: {result['decision']}")
    print(f"Reason: {result['reason']}")
    
    return result


if __name__ == "__main__":
    # Test with a sample company
    test_triage("SAS Shoes","https://stevescomfortshoes.com")
    test_triage("Bytes & Bots","https://bytesandbots.com")    	
