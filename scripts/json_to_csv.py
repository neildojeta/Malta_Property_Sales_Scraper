"""
Convert JSON data files to CSV format
"""
import sys
import json
import csv
from pathlib import Path

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from scripts.p_logging import get_logger

logger = get_logger('json_to_csv')

# Define paths
DATA_DIR = Path(__file__).parent.parent / 'data'


def json_to_csv(json_filename, csv_filename=None):
    """
    Convert JSON file to CSV format
    
    Args:
        json_filename: Name of the JSON file to convert
        csv_filename: Name of the output CSV file (optional, will use same name with .csv extension)
    """
    json_file = DATA_DIR / json_filename
    
    if not json_file.exists():
        logger.error(f"JSON file not found: {json_file}")
        return False
    
    # Generate CSV filename if not provided
    if csv_filename is None:
        csv_filename = json_filename.replace('.json', '.csv')
    
    csv_file = DATA_DIR / csv_filename
    
    try:
        # Read JSON data
        with open(json_file, 'r', encoding='utf-8') as f:
            content = f.read().strip()
            if not content:
                logger.error(f"File {json_file} is empty")
                return False
            data = json.loads(content)
        
        if not data:
            logger.warning(f"No data found in {json_file}")
            return False
        
        # Get all unique keys from all records
        all_keys = set()
        for record in data:
            if isinstance(record, dict):
                all_keys.update(record.keys())
        
        # Sort keys for consistent column order
        fieldnames = sorted(list(all_keys))
        
        # Write CSV file
        with open(csv_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            
            for record in data:
                if isinstance(record, dict):
                    writer.writerow(record)
        
        logger.info(f"Successfully converted {json_filename} to {csv_filename}")
        logger.info(f"Records converted: {len(data)}")
        logger.info(f"Columns: {len(fieldnames)}")
        return True
        
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON format in {json_filename}: {e}")
        return False
    except Exception as e:
        logger.error(f"Error converting {json_filename} to CSV: {e}")
        return False


def convert_malta_json():
    """Convert malta.json to malta.csv"""
    return json_to_csv('maltaproperty_listings1.json', 'maltaproperty_listings1.csv')


def convert_all_json_files():
    """Convert all JSON files in data directory to CSV"""
    json_files = list(DATA_DIR.glob('*.json'))
    
    if not json_files:
        logger.warning("No JSON files found in data directory")
        return
    
    logger.info(f"Found {len(json_files)} JSON files to convert")
    
    success_count = 0
    for json_file in json_files:
        logger.info(f"Converting {json_file.name}...")
        if json_to_csv(json_file.name):
            success_count += 1
    
    logger.info(f"Conversion completed: {success_count}/{len(json_files)} files converted successfully")


if __name__ == "__main__":
    # Convert malta.json to malta.csv
    convert_malta_json()