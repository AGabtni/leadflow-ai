"""
PROGRAMMATIC FILTER FOR AGENCY LEAD QUALIFICATION
Filters dev/web/software agencies from product companies

Output: PASS / REJECT / UNCLEAR
- PASS → Send to LLM research
- REJECT → Skip
- UNCLEAR → Send to LLM triage
"""

import requests
from bs4 import BeautifulSoup
from typing import Dict, List, Tuple
from urllib.parse import urlparse
import time

# ============================================================================
# SIGNAL DEFINITIONS
# ============================================================================

STRONG_REJECT_SIGNALS = [
    # SaaS/Product signup CTAs
    "sign up free", "start free trial", "start your trial", "free trial",
    "try for free", "get started free", "create account", "create your account",
    
    # SaaS/Product pricing
    "/pricing", "pricing plans", "view pricing", "see pricing",
    "per user", "per seat", "subscription plan", "subscription pricing",
    "monthly subscription", "annual subscription", "subscribe now", "subscribe today",
    
    # Product demo CTAs
    "book a demo", "schedule a demo", "request a demo", "get a demo",
    "watch demo", "product demo",
    
    # Platform/App language (more specific to avoid testimonial false positives)
    "try our platform", "use our platform", "on our platform",
    "download app", "download the app",
    "get the app", "app store", "google play", "chrome extension","our products",
    
    # Specific product types
    "saas platform", "saas provider", "automation platform", "ai platform",
    "management system", "management software", " ats ", "applicant tracking system",
    "applicant tracking software", "crm software", "erp software",
    "no-code platform", "low-code platform", "data pipeline",
    "etl platform", "elt platform", "route optimization", "compliance platform",
    "blockchain platform", "fintech platform", "mobile commerce platform",
    "recruiting platform", "recruitment platform", "ai agent", "ai analyst",
    "virtual data scientist", "predictive analytics", "predictive modeling",
    "auto ml", "automl", "mlops","digital platform",
    
    # Fintech/Investment platforms
    "invest with us", "invest today", "start investing", "investment platform",
    "investment returns", "lending platform", "lending protocol", "trade finance",
    "tokenization platform", "tokenize your", "tokenize assets",
    "real world assets", "real-world assets", "rwa platform", "defi platform",
    "web3 platform", "connect lenders and borrowers", "fractionalized investment",
    "fractional ownership platform", "digital asset platform"
]

NON_DEV_SERVICES_REJECT = [
    "payroll services provider", "payroll provider", "talent payroll",
    "crew payroll", "sag-aftra", "actor's equity", "payroll for talent",
    "bookkeeping services", "accounting firm", "tax preparation",
    "recruitment agency", "staffing agency", "executive search firm",
]

STRONG_PASS_SIGNALS = [
    # Client work language
    "client work", "client projects", "client portfolio",
    "clients we've worked with", "trusted by clients",
    
    # Agency self-identification
    "full-service agency", "digital agency", "web agency", "marketing agency",
    "creative agency", "design agency", "development agency", "software agency",
    "web development agency", "software development company",
    "mobile development studio", "development studio",
    
    # Dev-specific services
    "custom development", "custom software", "custom web development",
    "bespoke development", "web design and development", "mobile app development",
    "software development", "application development",
    
    # Engagement models
    "staff augmentation", "dedicated team", "dedicated developers",
    "nearshore team", "offshore team", "hire developers", "hire us",
    "let's work together",
    
    # Service delivery
    "our services", "/services", "services we offer", "what we do",
    "how we work", "our process", "discovery phase",
    
    # Portfolio/Case studies
    "featured projects",
    "recent projects", "projects delivered",
    
    # Quote/Consultation
    "get a quote", "request a quote", "free consultation", "free estimate",
    "discuss your project", "tell us about your project", "project budget",
    
    # Client testimonials / social proof (agencies show client feedback)
    "worked with us",
    "they redesigned", "they rebuilt", "they developed",
    "the team at", "their team",
    
    # Specific service offerings
    "ux/ui design", "ux design", "ui design",
    "frontend development", "backend development", "full-stack",
    "website development", "web development services",
    "consulting services", "technology consulting",
    "cto services", "fractional cto",
    "dedicated team", "flexible team",
]

REJECT_TLDS = ['.ai']

WEAK_PASS_SIGNALS = {'our clients', 'case studies', 'our work', 'portfolio', 'success stories',"working with", "partnered with"}


# ============================================================================
# SCRAPING FUNCTIONS
# ============================================================================
def scrape_homepage(domain: str, timeout: int = 15) -> Tuple[str, str]:
    """
    Enhanced scraping with multiple attempts and fallbacks
    """
    # Normalize domain
    domain = domain.strip()
    if not domain.startswith('http'):
        domain = f'https://{domain}'
    domain = domain.rstrip('/')
    
    # Different URL variations to try
    urls_to_try = [domain]
    
    # Add www variant if not present
    if '://www.' not in domain:
        urls_to_try.append(domain.replace('://', '://www.'))
    else:
        urls_to_try.append(domain.replace('://www.', '://'))
    
    # Different user agents
    user_agents = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15',
        'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
    ]
    
    for url in urls_to_try:
        for ua in user_agents:
            try:
                headers = {
                    'User-Agent': ua,
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.5',
                    'Accept-Encoding': 'gzip, deflate, br',
                    'Connection': 'keep-alive',
                    'Upgrade-Insecure-Requests': '1',
                }
                
                response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
                
                if response.status_code == 200 and len(response.text) > 500:
                    return response.text.lower(), response.url
                    
            except Exception:
                continue
    
    return "", ""

def scrape_about_page(domain: str, timeout: int = 15) -> Tuple[str, str]:
    """
    Try to scrape about page with multiple path variations
    """
    if not domain.startswith('http'):
        base_url = f'https://{domain}'
    else:
        base_url = domain.rstrip('/')
    
    about_paths = ['/about', '/about-us', '/about/', '/about-us/', '/company', '/who-we-are', '/our-story']
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    }
    
    for path in about_paths:
        try:
            response = requests.get(base_url + path, headers=headers, timeout=timeout, allow_redirects=True)
            if response.status_code == 200 and len(response.text) > 500:
                return response.text.lower(), response.url
        except:
            continue
    
    return "", ""


def extract_text_content(html: str) -> str:
    """Extract visible text from HTML"""
    if not html:
        return ""
    
    soup = BeautifulSoup(html, 'html.parser')
    
    for element in soup(['script', 'style', 'nav', 'footer', 'header', 'aside', 
                         'noscript', 'iframe', 'svg', 'meta', 'link']):
        element.decompose()
    
    for element in soup.find_all(style=lambda x: x and ('display:none' in str(x).replace(' ', '') or 'visibility:hidden' in str(x).replace(' ', ''))):
        element.decompose()
    
    for element in soup.find_all(['input', 'textarea', 'select', 'option', 'button']):
        element.decompose()
    
    text = soup.get_text(separator=' ')
    return ' '.join(text.split()).lower()


# ============================================================================
# SIGNAL DETECTION
# ============================================================================

def check_domain_signals(domain: str) -> Dict:
    """Check domain-level signals"""
    parsed = urlparse(domain if domain.startswith('http') else f'https://{domain}')
    netloc = parsed.netloc or domain.replace('https://', '').replace('http://', '').split('/')[0]
    tld = '.' + netloc.split('.')[-1] if '.' in netloc else ''
    
    return {
        'tld': tld,
        'tld_reject': tld in REJECT_TLDS,
        'domain_has_agency': 'agency' in netloc,
        'domain_has_studio': 'studio' in netloc,
        'domain_has_digital': 'digital' in netloc,
    }


def check_content_signals(text: str) -> Dict:
    """Check content-based signals"""
    content = text.lower() if text else ''
    strong_reject = [s for s in STRONG_REJECT_SIGNALS if s in content]
    non_dev_reject = [s for s in NON_DEV_SERVICES_REJECT if s in content]
    strong_pass = [s for s in STRONG_PASS_SIGNALS if s in content]
    
    return {
        'strong_reject_count': len(strong_reject),
        'strong_reject_matches': strong_reject[:5],
        'non_dev_reject_count': len(non_dev_reject),
        'non_dev_reject_matches': non_dev_reject[:5],
        'strong_pass_count': len(strong_pass),
        'strong_pass_matches': strong_pass[:5],
    }


# ============================================================================
# DECISION LOGIC
# ============================================================================

def make_decision(domain_signals: Dict, content_signals: Dict) -> Dict:
    """Make PASS/REJECT/UNCLEAR decision"""
    
    sr = content_signals['strong_reject_count']
    ndr = content_signals['non_dev_reject_count']
    sp = content_signals['strong_pass_count']
    
    reject_matches = content_signals['strong_reject_matches']
    pass_matches = content_signals['strong_pass_matches']
    
    strong_pass_matches = [s for s in pass_matches if s not in WEAK_PASS_SIGNALS]
    strong_pass_count = len(strong_pass_matches)
    
    # RULE 1: .ai domains
    if domain_signals['tld_reject']:
        return {'decision': 'REJECT', 'confidence': 'HIGH', 'reason': f"Domain TLD {domain_signals['tld']} indicates product company"}
    
    # RULE 2: Non-dev services
    if ndr >= 1:
        return {'decision': 'REJECT', 'confidence': 'HIGH', 'reason': f"Non-dev services: {', '.join(content_signals['non_dev_reject_matches'][:2])}"}
    
    # RULE 3: Strong product signals + no strong agency signals
    if sr >= 2 and strong_pass_count == 0:
        return {'decision': 'REJECT', 'confidence': 'HIGH', 'reason': f"Product signals: {', '.join(reject_matches[:3])}"}
    
    # RULE 4: Some reject + only weak pass = UNCLEAR (not reject - let LLM decide)
    if sr >= 1 and strong_pass_count == 0 and sp >= 1 :
        return {'decision': 'UNCLEAR', 'confidence': 'LOW', 
                'reason': f"Mixed signals - reject: {reject_matches[:2]}, pass: {pass_matches[:2]}"}
    
    # RULE 4b: Some reject + NO pass signals at all = reject
    if sr >= 1 and sp == 0 :
        return {'decision': 'REJECT', 'confidence': 'MEDIUM', 'reason': f"Product indicators: {', '.join(reject_matches[:2])}"}

    # RULE 5: Strong agency signals
    if strong_pass_count >= 2:
        return {'decision': 'PASS', 'confidence': 'HIGH', 'reason': f"Agency signals: {', '.join(strong_pass_matches[:3])}"}
    
    # RULE 6: One strong agency signal + no reject
    if strong_pass_count >= 1 and sr == 0:
        return {'decision': 'PASS', 'confidence': 'MEDIUM', 'reason': f"Agency signals: {', '.join(strong_pass_matches[:2])}"}

    # RULE 7: Some pass signals + no reject
    if sp >= 2 and sr == 0:
        return {'decision': 'PASS', 'confidence': 'LOW', 'reason': f"Agency indicators: {', '.join(pass_matches[:2])}"}
    
    # RULE 8: Domain suggests agency
    if domain_signals.get('domain_has_agency') or domain_signals.get('domain_has_studio') or domain_signals.get('domain_has_digital'):
        return {'decision': 'PASS', 'confidence': 'LOW', 'reason': "Domain name suggests agency"}
    
    # RULE 9: Mixed or insufficient
    return {'decision': 'UNCLEAR', 'confidence': 'LOW', 
            'reason': f"Mixed signals - reject: {reject_matches[:2]}, pass: {pass_matches[:2]}" if (sr > 0 or sp > 0) else "Insufficient signals"}


# ============================================================================
# MAIN FILTER FUNCTION
# ============================================================================

def programmatic_filter(company_name: str, domain: str, research_text: str = None,
                        check_about_on_unclear: bool = True) -> Dict:
    """
    Main filter function
    
    Returns:
        {
            'company_name': str,
            'domain': str,
            'decision': 'PASS' | 'REJECT' | 'UNCLEAR',
            'confidence': 'HIGH' | 'MEDIUM' | 'LOW',
            'reason': str,
            'page_checked': str,
            'signals': dict
        }
    """
    import math
    
    def is_empty(val):
        if val is None:
            return True
        if isinstance(val, float) and math.isnan(val):
            return True
        if isinstance(val, str) and val.strip().lower() in ('', 'nan', 'none', 'n/a'):
            return True
        return False
    
    if is_empty(company_name):
        company_name = "Unknown"
    else:
        company_name = str(company_name).strip()
    
    if is_empty(domain):
        return {
            'company_name': company_name, 'domain': '',
            'decision': 'REJECT', 'confidence': 'HIGH',
            'reason': 'No website provided',
            'page_checked': 'none', 'signals': {'error': 'no_website'}
        }
    
    domain = str(domain).strip()
    domain_signals = check_domain_signals(domain)
    
    # Early reject for .ai domains
    if domain_signals['tld_reject']:
        decision = make_decision(domain_signals, {
            'strong_reject_count': 0, 'strong_reject_matches': [],
            'non_dev_reject_count': 0, 'non_dev_reject_matches': [],
            'strong_pass_count': 0, 'strong_pass_matches': [],
        })
        return {'company_name': company_name, 'domain': domain, **decision,
                'page_checked': 'domain_only', 'signals': {'domain': domain_signals, 'content': None}}
    
    # Get content
    if research_text:
        text = research_text.lower()
        page_checked = 'research_text'
    else:
        html, _ = scrape_homepage(domain)
        page_checked = 'homepage'
        if not html:
            if check_about_on_unclear:
                html, _ = scrape_about_page(domain)
                page_checked = 'about'
            if not html:
                return {'company_name': company_name, 'domain': domain,
                        'decision': 'UNCLEAR', 'confidence': 'LOW',
                        'reason': 'Could not fetch homepage or about page',
                        'page_checked': 'failed', 'signals': {'domain': domain_signals, 'error': 'fetch_failed'}}
        text = extract_text_content(html)

    content_signals = check_content_signals(text)
    decision = make_decision(domain_signals, content_signals)
    
    # If UNCLEAR, try about page
    if decision['decision'] == 'UNCLEAR' and check_about_on_unclear and page_checked == 'homepage':
        about_html, _ = scrape_about_page(domain)
        if about_html:
            about_text = extract_text_content(about_html)
            combined_text = text + ' ' + about_text
            combined_signals = check_content_signals(combined_text)
            new_decision = make_decision(domain_signals, combined_signals)
            
            if new_decision['decision'] != 'UNCLEAR':
                return {'company_name': company_name, 'domain': domain, **new_decision,
                        'page_checked': 'homepage+about', 'signals': {'domain': domain_signals, 'content': combined_signals}}
            page_checked = 'homepage+about'
            content_signals = combined_signals
    
    return {'company_name': company_name, 'domain': domain, **decision,
            'page_checked': page_checked, 'signals': {'domain': domain_signals, 'content': content_signals}}


# ============================================================================
# TEST FUNCTION (for manual testing)
# ============================================================================

def test_filter(company_name: str, domain: str, research_text: str = None):
    """Test filter on a single company with detailed output"""
    print(f"\n{'='*60}")
    print(f"Testing: {company_name}")
    print(f"Domain: {domain}")
    print(f"{'='*60}")
    
    result = programmatic_filter(company_name, domain, research_text)
    
    print(f"\nDecision: {result['decision']} ({result['confidence']})")
    print(f"Reason: {result['reason']}")
    print(f"Page checked: {result['page_checked']}")
    
    if result.get('signals', {}).get('content'):
        signals = result['signals']['content']
        print(f"\nSignals found:")
        print(f"  Reject ({signals['strong_reject_count']}): {signals['strong_reject_matches']}")
        print(f"  Pass ({signals['strong_pass_count']}): {signals['strong_pass_matches']}")
    
    return result


if __name__ == "__main__":
    
    start_time = time.time()
    # Manual test examples
    test_filter("Goopter eCommerce Solutions", "https://goopter.com")
    
    elapsed_time = time.time() - start_time
    
    print(f"\n  Execution time:")
    print(f"      └─ Total:           {elapsed_time:.1f}s")
    print(f"      └─ Avg per company: {elapsed_time/6:.2f}s")