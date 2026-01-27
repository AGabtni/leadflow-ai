import pandas as pd
import sys
import os

def extract_companies(file_path):
    # Detect file type and read accordingly
    file_ext = os.path.splitext(file_path)[1].lower()
    
    if file_ext == '.csv':
        df = pd.read_csv(file_path)
    elif file_ext in ['.xlsx', '.xls']:
        df = pd.read_excel(file_path)
    else:
        print(f"Error: Unsupported file type '{file_ext}'. Please use .csv, .xlsx, or .xls")
        return
    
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
    
    count = 0
    for idx, row in df.iterrows():
        company_name = row[name_col]
        company_url = row[url_col]
        
        if pd.isna(company_name) or pd.isna(company_url):
            continue
        
        count += 1
        print(f"Company {count}: {company_name} - {company_url}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python extract_companies.py <file_path>")
        print("Supported formats: .csv, .xlsx, .xls")
        sys.exit(1)
    
    extract_companies(sys.argv[1])