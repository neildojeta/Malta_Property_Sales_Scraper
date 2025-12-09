"""
Script to remove duplicate data from CSV files based on specified columns
"""
import sys
import csv
import argparse
from pathlib import Path
from collections import OrderedDict

# Add src to path for logging
sys.path.append(str(Path(__file__).parent.parent))
from scripts.p_logging import get_logger

logger = get_logger('remove_duplicates')


def remove_duplicates_from_csv(input_file, output_file=None, duplicate_columns=None, keep='first'):
    """
    Remove duplicates from a CSV file
    
    Args:
        input_file (str): Path to input CSV file
        output_file (str, optional): Path to output CSV file. If None, overwrites input file
        duplicate_columns (list, optional): Columns to check for duplicates. If None, checks all columns
        keep (str): Which duplicate to keep - 'first' or 'last'
    
    Returns:
        tuple: (original_count, final_count, duplicates_removed)
    """
    input_path = Path(input_file)
    
    if not input_path.exists():
        logger.error(f"Input file not found: {input_file}")
        return None
    
    # If no output file specified, create backup and overwrite original
    if output_file is None:
        backup_file = input_path.with_suffix(f'{input_path.suffix}.backup')
        input_path.rename(backup_file)
        output_file = input_file
        logger.info(f"Created backup: {backup_file}")
    
    output_path = Path(output_file)
    
    try:
        # Read the CSV file
        with open(input_path if output_file != input_file else backup_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames
            
            if not fieldnames:
                logger.error("CSV file has no headers")
                return None
            
            # If no duplicate columns specified, use all columns except scraped_at
            if duplicate_columns is None:
                duplicate_columns = [col for col in fieldnames if col != 'scraped_at']
            
            # Validate duplicate columns exist
            missing_columns = [col for col in duplicate_columns if col not in fieldnames]
            if missing_columns:
                logger.error(f"Columns not found in CSV: {missing_columns}")
                return None
            
            logger.info(f"Checking for duplicates based on columns: {duplicate_columns}")
            
            # Read all rows
            all_rows = list(reader)
            original_count = len(all_rows)
            
            # Track unique combinations
            seen_combinations = OrderedDict()
            
            for row in all_rows:
                # Create a tuple of values for the duplicate columns
                key = tuple(row.get(col, '') for col in duplicate_columns)
                
                if key not in seen_combinations:
                    seen_combinations[key] = row
                else:
                    # Handle keep parameter
                    if keep == 'last':
                        seen_combinations[key] = row
                    # If keep == 'first', do nothing (keep existing)
            
            unique_rows = list(seen_combinations.values())
            final_count = len(unique_rows)
            duplicates_removed = original_count - final_count
            
        # Write the deduplicated data
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(unique_rows)
        
        logger.info(f"Duplicate removal completed:")
        logger.info(f"  Original rows: {original_count}")
        logger.info(f"  Final rows: {final_count}")
        logger.info(f"  Duplicates removed: {duplicates_removed}")
        logger.info(f"  Output saved to: {output_path}")
        
        return original_count, final_count, duplicates_removed
        
    except Exception as e:
        logger.error(f"Error processing CSV file: {e}", exc_info=True)
        return None


def remove_duplicates_by_listing_url(input_file, output_file=None):
    """
    Remove duplicates based on listing_url column (most common use case)
    
    Args:
        input_file (str): Path to input CSV file
        output_file (str, optional): Path to output CSV file
    
    Returns:
        tuple: (original_count, final_count, duplicates_removed)
    """
    return remove_duplicates_from_csv(
        input_file=input_file,
        output_file=output_file,
        duplicate_columns=['listing_url'],
        keep='last'  # Keep the most recent scrape
    )


def remove_duplicates_by_external_id(input_file, output_file=None):
    """
    Remove duplicates based on external_id column
    
    Args:
        input_file (str): Path to input CSV file
        output_file (str, optional): Path to output CSV file
    
    Returns:
        tuple: (original_count, final_count, duplicates_removed)
    """
    return remove_duplicates_from_csv(
        input_file=input_file,
        output_file=output_file,
        duplicate_columns=['external_id'],
        keep='last'  # Keep the most recent scrape
    )


def remove_duplicates_by_multiple_columns(input_file, output_file=None):
    """
    Remove duplicates based on multiple key columns (listing_url, external_id, title)
    
    Args:
        input_file (str): Path to input CSV file
        output_file (str, optional): Path to output CSV file
    
    Returns:
        tuple: (original_count, final_count, duplicates_removed)
    """
    return remove_duplicates_from_csv(
        input_file=input_file,
        output_file=output_file,
        duplicate_columns=['listing_url', 'external_id', 'title'],
        keep='last'  # Keep the most recent scrape
    )


def main():
    """Command line interface for the duplicate removal script"""
    parser = argparse.ArgumentParser(description='Remove duplicates from CSV files')
    parser.add_argument('input_file', help='Path to input CSV file')
    parser.add_argument('-o', '--output', help='Path to output CSV file (optional)')
    parser.add_argument('-c', '--columns', nargs='+', help='Columns to check for duplicates')
    parser.add_argument('-k', '--keep', choices=['first', 'last'], default='last', 
                       help='Which duplicate to keep (default: last)')
    parser.add_argument('--by-url', action='store_true', help='Remove duplicates by listing_url only')
    parser.add_argument('--by-id', action='store_true', help='Remove duplicates by external_id only')
    parser.add_argument('--by-multiple', action='store_true', 
                       help='Remove duplicates by listing_url, external_id, and title')
    
    args = parser.parse_args()
    
    # Determine which method to use
    if args.by_url:
        result = remove_duplicates_by_listing_url(args.input_file, args.output)
    elif args.by_id:
        result = remove_duplicates_by_external_id(args.input_file, args.output)
    elif args.by_multiple:
        result = remove_duplicates_by_multiple_columns(args.input_file, args.output)
    else:
        # Custom column specification
        result = remove_duplicates_from_csv(
            input_file=args.input_file,
            output_file=args.output,
            duplicate_columns=args.columns,
            keep=args.keep
        )
    
    if result:
        original, final, removed = result
        print(f"\nDuplicate removal summary:")
        print(f"Original rows: {original}")
        print(f"Final rows: {final}")
        print(f"Duplicates removed: {removed}")
        print(f"Reduction: {removed/original*100:.1f}%" if original > 0 else "")
    else:
        print("Duplicate removal failed. Check logs for details.")
        sys.exit(1)


if __name__ == "__main__":
    # Manual execution - specify your CSV file here
    csv_file = "data/cyprus_data/buysellcy_listings.csv"  # Change this to your CSV file path
    
    # Choose one of these methods:
    
    # Method 1: Remove duplicates by listing_url (most common)
    result = remove_duplicates_by_listing_url(csv_file)
    
    # Method 2: Remove duplicates by external_id
    # result = remove_duplicates_by_external_id(csv_file)
    
    # Method 3: Remove duplicates by multiple columns
    # result = remove_duplicates_by_multiple_columns(csv_file)
    
    # Method 4: Custom columns
    # result = remove_duplicates_from_csv(csv_file, duplicate_columns=['listing_url', 'title'])
    
    if result:
        original, final, removed = result
        print(f"\nDuplicate removal summary:")
        print(f"Original rows: {original}")
        print(f"Final rows: {final}")
        print(f"Duplicates removed: {removed}")
        print(f"Reduction: {removed/original*100:.1f}%" if original > 0 else "No reduction needed")
    else:
        print("Duplicate removal failed. Check logs for details.")