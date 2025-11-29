"""
Database upload script for Malta Property Aggregator
Uploads CSV data to Supabase database
"""
import sys
import csv
import json
import uuid
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.db_config import get_supabase_client
from scripts.p_logging import get_logger

logger = get_logger(__name__)

# Data directory
DATA_DIR = Path(__file__).parent.parent / 'data'


def upload_platforms_csv(csv_file: str = 'platforms.csv') -> bool:
    """
    Upload platforms.csv to the platforms table
    
    Args:
        csv_file: Name of the platforms CSV file
        
    Returns:
        bool: True if successful, False otherwise
    """
    filepath = DATA_DIR / csv_file
    
    if not filepath.exists():
        logger.error(f"Platforms CSV file not found: {filepath}")
        return False
    
    try:
        supabase = get_supabase_client()
        
        # Read CSV file
        platforms_data = []
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Map CSV columns to database columns
                platform = {
                    'id': row.get('id'),
                    'name': row.get('name'),
                    'base_url': row.get('base_url'),
                    'slug': row.get('slug'),
                    'source_type': row.get('source_type', 'scraper')
                }
                platforms_data.append(platform)
        
        if not platforms_data:
            logger.warning("No platform data found in CSV")
            return False
        
        # Insert or update platforms (upsert)
        logger.info(f"Uploading {len(platforms_data)} platforms to database...")
        
        response = supabase.table('platforms').upsert(
            platforms_data,
            on_conflict='slug'  # Update if slug already exists
        ).execute()
        
        logger.info(f"Successfully uploaded {len(platforms_data)} platforms")
        return True
        
    except Exception as e:
        logger.error(f"Error uploading platforms: {e}")
        return False


def get_platform_id_by_base_url(base_url: str) -> Optional[str]:
    """
    Get platform_id from base_url by querying the database
    
    Args:
        base_url: Base URL to look up
        
    Returns:
        str: Platform UUID if found, None otherwise
    """
    try:
        supabase = get_supabase_client()
        
        response = supabase.table('platforms').select('id').eq('base_url', base_url).execute()
        
        if response.data and len(response.data) > 0:
            return response.data[0]['id']
        
        logger.warning(f"No platform found for base_url: {base_url}")
        return None
        
    except Exception as e:
        logger.error(f"Error getting platform_id for {base_url}: {e}")
        return None


def upload_listings_csv(csv_file: str, platform_base_url: str) -> bool:
    """
    Upload listings CSV to the listings table
    
    Args:
        csv_file: Name of the listings CSV file
        platform_base_url: Base URL to identify the platform
        
    Returns:
        bool: True if successful, False otherwise
    """
    filepath = DATA_DIR / csv_file
    
    if not filepath.exists():
        logger.error(f"Listings CSV file not found: {filepath}")
        return False
    
    # Get platform_id
    platform_id = get_platform_id_by_base_url(platform_base_url)
    if not platform_id:
        logger.error(f"Could not find platform_id for base_url: {platform_base_url}")
        return False
    
    try:
        supabase = get_supabase_client()
        
        # Read CSV file
        listings_data = []
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Parse image_links JSON
                image_urls = []
                try:
                    if row.get('image_links'):
                        image_urls = json.loads(row.get('image_links', '[]'))
                except json.JSONDecodeError:
                    image_urls = []
                
                # Parse numeric fields
                try:
                    bedrooms = int(row.get('bedrooms')) if row.get('bedrooms') and row.get('bedrooms').isdigit() else None
                except (ValueError, TypeError):
                    bedrooms = None
                
                try:
                    bathrooms = int(row.get('bathrooms')) if row.get('bathrooms') and row.get('bathrooms').isdigit() else None
                except (ValueError, TypeError):
                    bathrooms = None
                
                try:
                    price = float(row.get('price').replace(',', '')) if row.get('price') and row.get('price').replace(',', '').replace('.', '').isdigit() else None
                except (ValueError, TypeError, AttributeError):
                    price = None
                
                # Parse scraped_at timestamp and convert to ISO string
                scraped_at = None
                if row.get('scraped_at'):
                    try:
                        parsed_datetime = datetime.fromisoformat(row.get('scraped_at'))
                        scraped_at = parsed_datetime.isoformat()  # Convert to ISO string for JSON serialization
                    except ValueError:
                        scraped_at = None
                
                # Map CSV columns to database columns
                listing = {
                    'platform_id': platform_id,
                    'external_id': row.get('ref') or str(uuid.uuid4()),  # Use ref as external_id, fallback to UUID
                    'external_url': row.get('listing_url'),
                    'location': row.get('location'),
                    'property_type': row.get('property_type'),
                    'bedrooms': bedrooms,
                    'bathrooms': bathrooms,
                    'size': row.get('size'),
                    'price': price,
                    'currency': row.get('currency', 'EUR'),
                    'title': row.get('title'),
                    'description': row.get('property_description'),
                    'image_urls': image_urls,
                    'contact_num': row.get('contact_num'),
                    'scraped_at': scraped_at
                }
                
                # Remove None values
                listing = {k: v for k, v in listing.items() if v is not None}
                
                listings_data.append(listing)
        
        if not listings_data:
            logger.warning("No listing data found in CSV")
            return False
        
        # Insert listings (upsert to avoid duplicates)
        logger.info(f"Uploading {len(listings_data)} listings to database...")
        
        # Process in batches to avoid hitting API limits
        batch_size = 100
        for i in range(0, len(listings_data), batch_size):
            batch = listings_data[i:i + batch_size]
            
            response = supabase.table('listings').upsert(
                batch,
                on_conflict='platform_id,external_id'  # Update if platform + external_id already exists
            ).execute()
            
            logger.info(f"Uploaded batch {i//batch_size + 1}: {len(batch)} listings")
        
        logger.info(f"Successfully uploaded {len(listings_data)} listings")
        return True
        
    except Exception as e:
        logger.error(f"Error uploading listings from {csv_file}: {e}")
        return False


def upload_all_csv_files():
    """
    Upload all CSV files in the data directory to Supabase
    """
    logger.info("Starting database upload process...")
    
    # First, upload platforms
    platforms_success = upload_platforms_csv('platforms.csv')
    if not platforms_success:
        logger.error("Failed to upload platforms. Aborting.")
        return False
    
    # Then upload listings from various scrapers
    csv_files_and_platforms = [
        ('propertymarket_listings.csv', 'https://www.propertymarket.com.mt'),
        ('maltaproperty_listings.csv', 'https://maltaproperty.com'),
    ]
    
    total_success = True
    
    for csv_file, platform_base_url in csv_files_and_platforms:
        if (DATA_DIR / csv_file).exists():
            logger.info(f"Processing {csv_file}...")
            success = upload_listings_csv(csv_file, platform_base_url)
            if not success:
                logger.error(f"Failed to upload {csv_file}")
                total_success = False
        else:
            logger.info(f"Skipping {csv_file} - file not found")
    
    if total_success:
        logger.info(" All CSV files uploaded successfully!")
    else:
        logger.warning(" Some files failed to upload. Check logs for details.")
    
    return total_success


def clear_all_tables():
    """
    Clear all data from listings and platforms tables (for testing)
    WARNING: This will delete all data!
    """
    try:
        supabase = get_supabase_client()
        
        # Clear listings first (due to foreign key constraints)
        supabase.table('listings').delete().neq('id', '').execute()
        logger.info("Cleared listings table")
        
        # Clear platforms
        supabase.table('platforms').delete().neq('id', '').execute()
        logger.info("Cleared platforms table")
        
        logger.info(" All tables cleared successfully!")
        return True
        
    except Exception as e:
        logger.error(f"Error clearing tables: {e}")
        return False


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Upload CSV data to Supabase')
    parser.add_argument('--clear', action='store_true', help='Clear all tables before upload')
    parser.add_argument('--platforms-only', action='store_true', help='Upload only platforms.csv')
    parser.add_argument('--listings-only', action='store_true', help='Upload only listings CSV files')
    
    args = parser.parse_args()
    
    if args.clear:
        logger.warning(" CLEARING ALL TABLES!")
        if input("Are you sure? Type 'yes' to confirm: ").lower() == 'yes':
            clear_all_tables()
        else:
            logger.info("Operation cancelled")
            exit()
    
    if args.platforms_only:
        upload_platforms_csv()
    elif args.listings_only:
        # Upload listings only
        csv_files_and_platforms = [
            ('propertymarket_listings.csv', 'https://www.propertymarket.com.mt'),
            ('maltaproperty_listings.csv', 'https://maltaproperty.com'),
        ]
        
        for csv_file, platform_base_url in csv_files_and_platforms:
            if (DATA_DIR / csv_file).exists():
                upload_listings_csv(csv_file, platform_base_url)
    else:
        upload_all_csv_files()
