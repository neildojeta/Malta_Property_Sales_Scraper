"""
Script to fix bedroom and bathroom data in remax_malta_listings.csv
Moves values greater than 8 from bedrooms or bathrooms columns to plot_size
"""
import sys
import csv
from pathlib import Path

# Add src to path
sys.path.append(str(Path(__file__).parent.parent))

from scripts.p_logging import get_logger

logger = get_logger(__name__)

# Data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
INPUT_FILE = DATA_DIR / 'remax_malta_listings.csv'
OUTPUT_FILE = DATA_DIR / 'remax_malta_listings_fixed.csv'


def fix_bedroom_bathroom_data():
    """
    Read CSV and move values > 8 from bedrooms/bathrooms to plot_size
    """
    if not INPUT_FILE.exists():
        logger.error(f"Input file not found: {INPUT_FILE}")
        return False
    
    try:
        rows_fixed = 0
        total_rows = 0
        
        # Read all rows
        with open(INPUT_FILE, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames
            rows = list(reader)
        
        # Process each row
        for row in rows:
            total_rows += 1
            fixed = False
            
            # Check bedrooms
            bedrooms = row.get('bedrooms', '').strip()
            if bedrooms and bedrooms.isdigit():
                bedrooms_val = int(bedrooms)
                if bedrooms_val > 8:
                    logger.info(f"Moving bedrooms value {bedrooms_val} to plot_size for listing {row.get('external_id')}")
                    # Move to plot_size if plot_size is empty
                    if not row.get('plot_size') or row.get('plot_size').strip() == '':
                        row['plot_size'] = bedrooms
                    row['bedrooms'] = ''
                    fixed = True
            
            # Check bathrooms
            bathrooms = row.get('bathrooms', '').strip()
            if bathrooms and bathrooms.isdigit():
                bathrooms_val = int(bathrooms)
                if bathrooms_val > 8:
                    logger.info(f"Moving bathrooms value {bathrooms_val} to plot_size for listing {row.get('external_id')}")
                    # Move to plot_size if plot_size is empty
                    if not row.get('plot_size') or row.get('plot_size').strip() == '':
                        row['plot_size'] = bathrooms
                    row['bathrooms'] = ''
                    fixed = True
            
            if fixed:
                rows_fixed += 1
        
        # Write output file
        with open(OUTPUT_FILE, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        
        logger.info(f"Fixed {rows_fixed} out of {total_rows} rows")
        logger.info(f"Output saved to: {OUTPUT_FILE}")
        
        # Ask user if they want to replace the original file
        response = input(f"\nReplace original file {INPUT_FILE.name}? (yes/no): ").lower().strip()
        if response == 'yes':
            OUTPUT_FILE.replace(INPUT_FILE)
            logger.info(f"Replaced {INPUT_FILE}")
        else:
            logger.info(f"Original file kept. Fixed version saved as {OUTPUT_FILE}")
        
        return True
        
    except Exception as e:
        logger.error(f"Error fixing data: {e}")
        return False


if __name__ == "__main__":
    logger.info("Starting bedroom/bathroom data fix...")
    success = fix_bedroom_bathroom_data()
    
    if success:
        logger.info("✓ Data fix completed successfully!")
    else:
        logger.error("✗ Data fix failed")
