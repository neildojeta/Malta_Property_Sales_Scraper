#!/usr/bin/env python3
"""
Script to rearrange columns in maltaproperty_listings1.csv to the specified order.
Updated to include size column cleaning functionality.
"""

import csv
import os
import sys
import re
from pathlib import Path

# def rearrange_csv_columns(input_file, output_file=None, target_columns=None):
#     """
#     Rearrange CSV columns to match the target column order.
#     
#     Args:
#         input_file (str): Path to input CSV file
#         output_file (str): Path to output CSV file (if None, overwrites input file)
#         target_columns (list): List of column names in desired order
#     """
#     
#     # Default target column order
#     if target_columns is None:
#         target_columns = [
#             'listing_url',
#             'external_id', 
#             'location',
#             'title',
#             'property_type',
#             'bedrooms',
#             'bathrooms', 
#             'size',
#             'currency',
#             'price',
#             'property_description',
#             'contact_num',
#             'ref',
#             'image_links',
#             'scraped_at'
#         ]
#     
#     # Check if input file exists
#     if not os.path.exists(input_file):
#         print(f"Error: Input file '{input_file}' does not exist.")
#         return False
#     
#     # If no output file specified, use input file
#     if output_file is None:
#         output_file = input_file
#         # Create backup
#         backup_file = input_file + '.backup'
#         print(f"Creating backup: {backup_file}")
#         os.rename(input_file, backup_file)
#         input_file = backup_file
#     
#     try:
#         with open(input_file, 'r', encoding='utf-8') as infile:
#             reader = csv.DictReader(infile)
#             original_columns = reader.fieldnames
#             
#             print(f"Original columns: {original_columns}")
#             print(f"Target columns: {target_columns}")
#             
#             # Check if all target columns exist in original data
#             missing_columns = [col for col in target_columns if col not in original_columns]
#             if missing_columns:
#                 print(f"Warning: Missing columns in original data: {missing_columns}")
#             
#             # Check for extra columns in original data
#             extra_columns = [col for col in original_columns if col not in target_columns]
#             if extra_columns:
#                 print(f"Warning: Extra columns in original data (will be dropped): {extra_columns}")
#             
#             # Filter target columns to only include those that exist
#             available_columns = [col for col in target_columns if col in original_columns]
#             print(f"Columns to be written: {available_columns}")
#             
#             # Read all data
#             rows = list(reader)
#             print(f"Total rows to process: {len(rows)}")
#         
#         # Write rearranged data
#         with open(output_file, 'w', encoding='utf-8', newline='') as outfile:
#             writer = csv.DictWriter(outfile, fieldnames=available_columns)
#             writer.writeheader()
#             
#             for row in rows:
#                 # Create new row with only the available columns in the correct order
#                 new_row = {col: row.get(col, '') for col in available_columns}
#                 writer.writerow(new_row)
#         
#         print(f"Successfully rearranged columns in '{output_file}'")
#         print(f"New column order: {available_columns}")
#         return True
#         
#     except Exception as e:
#         print(f"Error processing file: {str(e)}")
#         # If there was an error and we created a backup, restore it
#         if output_file == input_file.replace('.backup', '') and os.path.exists(input_file):
#             os.rename(input_file, output_file)
#             print("Restored backup file due to error.")
#         return False


def clean_size_column(input_file, output_file=None):
    """
    Clean the size column to contain only numerical values.
    
    Examples:
        "Plot 160sqm" -> "160"
        "240 M2" -> "240" 
        "120sqm" -> "120"
        "No size info" -> ""
    
    Args:
        input_file (str): Path to input CSV file
        output_file (str): Path to output CSV file (if None, overwrites input file)
    
    Returns:
        bool: True if successful, False otherwise
    """
    # Check if input file exists
    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' does not exist.")
        return False
    
    # If no output file specified, use input file
    if output_file is None:
        output_file = input_file
        # Create backup
        backup_file = input_file + '.backup'
        print(f"Creating backup: {backup_file}")
        try:
            os.rename(input_file, backup_file)
            input_file = backup_file
        except FileExistsError:
            # If backup already exists, use a timestamp
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_file = input_file + f'.backup_{timestamp}'
            print(f"Backup file exists, using: {backup_file}")
            os.rename(input_file, backup_file)
            input_file = backup_file
    
    try:
        rows_processed = 0
        rows_modified = 0
        
        with open(input_file, 'r', encoding='utf-8') as infile:
            reader = csv.DictReader(infile)
            original_columns = reader.fieldnames
            
            if 'size' not in original_columns:
                print("Warning: 'size' column not found in the CSV file.")
                print(f"Available columns: {original_columns}")
                return False
            
            print(f"Found 'size' column. Processing rows...")
            
            # Read all data and clean size column
            rows = []
            for row in reader:
                rows_processed += 1
                original_size = row.get('size', '')
                
                if original_size and original_size.strip():
                    # Extract numerical value using regex
                    size_match = re.search(r'(\d+)', original_size)
                    if size_match:
                        cleaned_size = size_match.group(1)
                        if cleaned_size != original_size:
                            rows_modified += 1
                            print(f"Row {rows_processed}: '{original_size}' -> '{cleaned_size}'")
                        row['size'] = cleaned_size
                    else:
                        # No numerical value found, set to empty
                        if original_size != '':
                            rows_modified += 1
                            print(f"Row {rows_processed}: '{original_size}' -> '' (no numerical value found)")
                        row['size'] = ''
                else:
                    # Size is already empty or None
                    row['size'] = ''
                
                rows.append(row)
        
        # Write cleaned data
        with open(output_file, 'w', encoding='utf-8', newline='') as outfile:
            writer = csv.DictWriter(outfile, fieldnames=original_columns)
            writer.writeheader()
            writer.writerows(rows)
        
        print(f"\n✅ Size column cleaning completed successfully!")
        print(f"Total rows processed: {rows_processed}")
        print(f"Rows modified: {rows_modified}")
        print(f"Output file: {output_file}")
        return True
        
    except Exception as e:
        print(f"Error processing file: {str(e)}")
        # If there was an error and we created a backup, restore it
        if output_file == input_file.replace('.backup', '').replace('.backup_' + input_file.split('.backup_')[-1], '') and os.path.exists(input_file):
            os.rename(input_file, output_file)
            print("Restored backup file due to error.")
        return False


def main():
    """Main function to run the script."""
    
    # Get the script directory and construct paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    csv_file = project_root / "data" / "maltaproperty_listings.csv"
    
    print(f"Processing file: {csv_file}")
    
    # # Target column order (commented out - rearrange function is disabled)
    # target_columns = [
    #     'listing_url',
    #     'external_id', 
    #     'location',
    #     'title',
    #     'property_type',
    #     'bedrooms',
    #     'bathrooms', 
    #     'size',
    #     'currency',
    #     'price',
    #     'property_description',
    #     'contact_num',
    #     'ref',
    #     'image_links',
    #     'scraped_at'
    # ]
    
    # # Rearrange columns (commented out)
    # success = rearrange_csv_columns(str(csv_file), target_columns=target_columns)
    
    # Clean size column to contain only numerical values
    success = clean_size_column(str(csv_file))
    
    if success:
        print("\n✅ Size column cleaning completed successfully!")
        print("The 'size' column now contains only numerical values.")
    else:
        print("\n❌ Size column cleaning failed!")
        sys.exit(1)

if __name__ == "__main__":
    main()