"""
Quick cleanup for tier2_general.csv
Usage: python cleanup_general.py tier2_general.csv
"""
import pandas as pd
import sys

GARBAGE_TECH = {
    "cloudflare hosting and microsoft office 365",
    "cloudflare hosting",
    "cloudflare dns",
    "google cloud hosting",
    "google cloud hosting and wix",
    "google cloud hosting and ai",
    "microsoft azure hosting and google cloud hosting",
    "godaddy hosting",
    "cloud applications and embedded systems",
    "custom application development",
    "custom application design and development",
    "cloud-native applications and microservice architecture",
    "oracle financials dba",
    "oracle cloud and pl/sql",
    "microsoft sharepoint and office 365",
    "microsoft sharepoint",
    "microsoft power bi",
    "power bi",
    "snowflake",
    "automation anywhere and uipath",
    "gis solutions",
    "nsone and netlify",
    "oracle and google cloud hosting",
    "oracle cloud and salesforce",
    "aws glue data catalog",
    "azure devops and wordpress",
    "google cloud hosting and microsoft office 365",
    "microsoft sharepoint and wordpress",
    "microsoft sql server",
    "oracle erp",
    "wordpress and oracle erp",
    "python and aws glue data catalog",
    "salesforce and ai",
    "wordpress and ai",
    "ai and data analytics",
    "ai and google apps",
    "ai and github hosting",
    "ai and render",
    "nocode and ai",
    "google apps",
    "software development",
    "filmaker and claris connect",
}

# Also partial matches — if tech_stack contains any of these, replace
GARBAGE_CONTAINS = [
    "azure devops",
    "google cloud hosting",
    "cloudflare",
    "office 365",
    "azure cloud services",
]

def is_garbage(tech: str) -> bool:
    t = tech.lower().strip()
    if t in GARBAGE_TECH:
        return True
    for pattern in GARBAGE_CONTAINS:
        if pattern in t:
            return True
    return False

def main():
    if len(sys.argv) < 2:
        print("Usage: python cleanup_general.py tier2_general.csv")
        sys.exit(1)
    
    f = sys.argv[1]
    df = pd.read_csv(f)
    
    # Count before
    garbage_count = df['tech_stack'].apply(lambda x: is_garbage(str(x))).sum()
    print(f"Found {garbage_count} garbage tech_stack values out of {len(df)}")
    
    # Replace garbage tech_stack
    df['tech_stack'] = df['tech_stack'].apply(
        lambda x: "software development" if is_garbage(str(x)) else x
    )
    
    # Replace niche "general" with "software development"
    if 'niche' in df.columns:
        df['niche'] = df['niche'].replace('general', 'software development')
    
    # Save
    out = f.replace('.csv', '_cleaned.csv')
    df.to_csv(out, index=False)
    print(f"Cleaned. Saved to: {out}")
    print(f"\nRemaining unique tech_stack values:")
    for val, count in df['tech_stack'].value_counts().head(20).items():
        print(f"  {count:>3}x  {val}")

if __name__ == "__main__":
    main()