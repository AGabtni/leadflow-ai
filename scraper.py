from bs4 import BeautifulSoup
import cloudscraper
from typing import Tuple

# Create cloudscraper instance

scraper = cloudscraper.create_scraper(
    browser={
        "browser": "chrome",
        "platform": "windows",
        "desktop": True,
    }
)

def scrape_homepage(domain: str, timeout: int = 15) -> Tuple[str, str]:
    """
    Enhanced scraping with cloudscraper for Cloudflare bypass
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
    
    for url in urls_to_try:
        try:
            response = scraper.get(url, timeout=timeout, allow_redirects=True)
            if response.status_code == 200 and len(response.text) > 500:
                return response.text.lower(), response.url
                
        except Exception:
            continue
    
    return "", ""

def scrape_about_page(domain: str, timeout: int = 5) -> Tuple[str, str]:
    """
    Try to scrape about page with cloudscraper
    """
    if not domain.startswith('http'):
        base_url = f'https://{domain}'
    else:
        base_url = domain.rstrip('/')
    
    about_paths = ['/about', '/about-us', '/about/', '/about-us/', '/company', '/who-we-are', '/our-story']
    
    for path in about_paths:
        try:
            response = scraper.get(base_url + path, timeout=timeout, allow_redirects=True)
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