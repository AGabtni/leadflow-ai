import pandas as pd
import sys
import os

def extract_companies(file_path, output_file=None):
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
        # Prioritize "company name" over just "name"
        if 'company' in col_lower and 'name' in col_lower:
            name_col = col
        elif 'name' in col_lower and name_col is None and 'first' not in col_lower and 'last' not in col_lower:
            name_col = col
        
        # Prioritize "website" over "url", and exclude "linkedin"
        if 'website' in col_lower:
            url_col = col
        elif url_col is None and 'linkedin' not in col_lower and any(keyword in col_lower for keyword in ['url', 'link']):
            url_col = col
    
    if name_col is None or url_col is None:
        print("Error: Could not find company name or URL columns")
        return
    
    # Collect results
    results = []
    count = 0
    for idx, row in df.iterrows():
        company_name = row[name_col]
        company_url = row[url_col]
        
        if pd.isna(company_name) or pd.isna(company_url):
            continue
        
        count += 1
        line = f"Company {count}: {company_name} - {company_url}"
        results.append(line)
        print(line)
    
    # Save to file if output_file is specified
    if output_file:
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(results))
        print(f"\n✅ Results saved to: {output_file}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python extract_companies.py <file_path> [output_file]")
        print("Supported formats: .csv, .xlsx, .xls")
        print("\nExamples:")
        print("  python extract_companies.py companies.csv")
        print("  python extract_companies.py companies.xlsx output.txt")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else 'output.txt'
    
    extract_companies(input_file, output_file)