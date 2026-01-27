import pandas as pd
import sys

def extract_companies(excel_file):
    df = pd.read_excel(excel_file)
    
    name_col = None
    url_col = None
    
    for col in df.columns:
        col_lower = str(col).lower()
        if 'name' in col_lower and name_col is None:
            name_col = col
        if any(keyword in col_lower for keyword in ['url', 'website', 'link']) and url_col is None:
            url_col = col
    
    if name_col is None or url_col is None:
        print("Error: Could not find company name or URL columns")
        return
    
    for idx, row in df.iterrows():
            company_name = row[name_col]
            company_url = row[url_col]
            
            if pd.isna(company_name) or pd.isna(company_url):
                continue
                
            print(f"Company {idx + 1}: {company_name} - {company_url}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python extract_companies.py <excel_file>")
        sys.exit(1)
    
    extract_companies(sys.argv[1])