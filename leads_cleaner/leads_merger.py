import pandas as pd
import os
from pathlib import Path
import glob

def detect_and_export_duplicates(tier_merged_dfs, output_folder):
    """
    Detect duplicate companies across all tier DataFrames and export them to a separate Excel file.
    
    Args:
        tier_merged_dfs (dict): Dictionary of tier names and their merged DataFrames
        output_folder (str): Path to output folder
    """
    print("\nDetecting duplicate companies across all tiers...")
    
    # Combine all tier data with tier information
    all_data_with_tier = []
    
    for tier, df in tier_merged_dfs.items():
        if not df.empty:
            # Check if Company column exists
            company_col = None
            for col in df.columns:
                if 'company' in col.lower():
                    company_col = col
                    break
            
            if company_col is None:
                print(f"Warning: No 'Company' column found in {tier} data. Skipping duplicate detection for this tier.")
                continue
            
            # Add tier information to track where each row comes from
            df_copy = df.copy()
            df_copy['Output_Excel'] = tier.replace(' ', '_') + '.xlsx'
            all_data_with_tier.append(df_copy)
    
    if not all_data_with_tier:
        print("No data with Company column found for duplicate detection.")
        return
    
    # Combine all data
    combined_df = pd.concat(all_data_with_tier, ignore_index=True)
    
    # Find the company column name
    company_col = None
    for col in combined_df.columns:
        if 'company' in col.lower():
            company_col = col
            break
    
    if company_col is None:
        print("No Company column found in combined data.")
        return
    
    # Find duplicates based on company name
    company_counts = combined_df[company_col].value_counts()
    duplicate_companies = company_counts[company_counts > 1].index.tolist()
    
    if not duplicate_companies:
        print("No duplicate companies found across all files.")
        return
    
    print(f"Found {len(duplicate_companies)} companies with duplicates")
    
    # Get all rows for duplicate companies
    duplicate_rows = combined_df[combined_df[company_col].isin(duplicate_companies)].copy()
    
    # Sort by company name so duplicates appear together
    duplicate_rows = duplicate_rows.sort_values(by=company_col)
    
    # Create the duplicates Excel file
    output_path = os.path.join(output_folder, "DUPLICATES.xlsx")
    
    try:
        duplicate_rows.to_excel(output_path, index=False)
        print(f"Created DUPLICATES.xlsx with {len(duplicate_rows)} rows ({len(duplicate_companies)} unique companies)")
        
        # Print summary of duplicates
        print("\nDuplicate companies summary:")
        for company in duplicate_companies[:10]:  # Show first 10
            count = company_counts[company]
            tiers = duplicate_rows[duplicate_rows[company_col] == company]['Output_Excel'].unique()
            print(f"  {company}: {count} occurrences across {', '.join(tiers)}")
        
        if len(duplicate_companies) > 10:
            print(f"  ... and {len(duplicate_companies) - 10} more companies with duplicates")
            
    except Exception as e:
        print(f"Error creating duplicates file: {str(e)}")

def merge_files_by_tier(input_folder, output_folder=None):
    """
    Merges Excel and CSV files from input_folder and separates them by Tier values.
    
    Args:
        input_folder (str): Path to folder containing Excel (.xlsx, .xls) and CSV files
        output_folder (str): Path to output folder (defaults to input_folder if None)
    """
    
    # Set output folder to input folder if not specified
    if output_folder is None:
        output_folder = input_folder
    
    # Create output folder if it doesn't exist
    os.makedirs(output_folder, exist_ok=True)
    
    # Find all Excel and CSV files in the input folder
    data_files = []
    for extension in ['*.xlsx', '*.xls', '*.csv']:
        data_files.extend(glob.glob(os.path.join(input_folder, extension)))
    
    if not data_files:
        print(f"No Excel or CSV files found in {input_folder}")
        return
    
    print(f"Found {len(data_files)} files to process")
    
    # Dictionary to store dataframes for each tier
    tier_dataframes = {
        'TIER 1': [],
        'TIER 2': [],
        'TIER 3': [],
        'UNCLASSIFIED': []
    }
    
    # Process each file
    for file_path in data_files:
        try:
            print(f"Processing: {os.path.basename(file_path)}")
            
            # Read the file (CSV or Excel)
            if file_path.lower().endswith('.csv'):
                df = pd.read_csv(file_path)
            else:
                df = pd.read_excel(file_path)
            
            # Check if 'Tier' column exists
            if 'Tier' not in df.columns:
                print(f"Warning: 'Tier' column not found in {os.path.basename(file_path)}. Adding to UNCLASSIFIED.")
                # Add entire file to UNCLASSIFIED if no Tier column
                tier_dataframes['UNCLASSIFIED'].append(df.copy())
                continue
            
            # Group by Tier and add to respective lists
            for tier in ['TIER 1', 'TIER 2', 'TIER 3', 'UNCLASSIFIED']:
                tier_data = df[df['Tier'] == tier].copy()
                if not tier_data.empty:
                    tier_dataframes[tier].append(tier_data)
            
            # Check for any rows with unexpected tier values
            known_tiers = {'TIER 1', 'TIER 2', 'TIER 3', 'UNCLASSIFIED'}
            actual_tiers = set(df['Tier'].unique())
            unknown_tiers = actual_tiers - known_tiers
            
            if unknown_tiers:
                print(f"Warning: Found unexpected tier values in {os.path.basename(file_path)}: {unknown_tiers}")
                # Add unknown tiers to UNCLASSIFIED
                for unknown_tier in unknown_tiers:
                    unknown_data = df[df['Tier'] == unknown_tier].copy()
                    tier_dataframes['UNCLASSIFIED'].append(unknown_data)
                    
        except Exception as e:
            print(f"Error processing {file_path}: {str(e)}")
            continue
    
    # Merge and save files for each tier
    tier_merged_dfs = {}
    for tier, dataframes_list in tier_dataframes.items():
        if dataframes_list:  # Only create file if there's data
            try:
                # Concatenate all dataframes for this tier
                merged_df = pd.concat(dataframes_list, ignore_index=True)
                tier_merged_dfs[tier] = merged_df
                
                # Create output filename
                safe_tier_name = tier.replace(' ', '_').replace('/', '_')
                output_filename = f"{safe_tier_name}.xlsx"
                output_path = os.path.join(output_folder, output_filename)
                
                # Save to Excel
                merged_df.to_excel(output_path, index=False)
                print(f"Created {output_filename} with {len(merged_df)} rows")
                
            except Exception as e:
                print(f"Error creating file for {tier}: {str(e)}")
        else:
            print(f"No data found for {tier}")
    
    # Detect and export duplicates
    detect_and_export_duplicates(tier_merged_dfs, output_folder)

def main():
    """
    Main function to run the script
    """
    print("Excel/CSV Tier Merger with Duplicate Detection")
    print("=" * 50)
    print("This script will:")
    print("1. Process CSV, Excel (.xlsx, .xls) files in the specified folder")
    print("2. Split data by Tier values into separate Excel files")
    print("3. Detect duplicate companies across all data and create DUPLICATES.xlsx")
    print()
    
    # You can modify these paths as needed
    input_folder = input("Enter the path to the folder containing files: ").strip()
    
    # Validate input folder
    if not os.path.exists(input_folder):
        print(f"Error: Folder '{input_folder}' does not exist.")
        return
    
    # Ask for output folder (optional)
    output_folder = input("Enter output folder path (press Enter to use same as input): ").strip()
    if not output_folder:
        output_folder = input_folder
    
    try:
        merge_files_by_tier(input_folder, output_folder)
        print("\nProcessing complete!")
        print("Check the output folder for:")
        print("- TIER_1.xlsx, TIER_2.xlsx, TIER_3.xlsx, UNCLASSIFIED.xlsx")
        print("- DUPLICATES.xlsx (if any duplicate companies were found)")
        
    except Exception as e:
        print(f"An error occurred: {str(e)}")

if __name__ == "__main__":
    # Example usage:
    # merge_files_by_tier("path/to/your/files", "path/to/output")
    
    main()