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
DATA_DIR = Path(__file__).parent.parent / 'data' / 'cyprus_data'

# CSV files and their corresponding platform base URLs
CSV_FILES_AND_PLATFORMS = [
    # Malta Platforms
    # ('propertymarket_listings.csv', 'https://www.propertymarket.com.mt'),
    # ('maltaproperty_listings.csv', 'https://www.maltaproperty.com'),
    # ('remax_malta_listings.csv', 'https://www.remax-malta.com'),
    # ('benestates_listings.csv', 'https://www.benestates.com'),
    # ('frank_salt_listings.csv', 'https://www.franksalt.com.mt'),
    # ('dhalia_listings.csv', 'https://www.dhalia.com'),
    # ('indomio_listings.csv', 'https://www.indomio.com.mt'),

    # Cyprus Platforms
    # ('bazaraki_listings.csv', 'https://www.bazaraki.com'),
    ('buysellcy_listings.csv', 'https://www.buysellcyprus.com'),
]


# def upload_platforms_csv(csv_file: str = 'platforms.csv') -> bool:
#     """
#     Upload platforms.csv to the platforms table
    
#     Args:
#         csv_file: Name of the platforms CSV file
        
#     Returns:
#         bool: True if successful, False otherwise
#     """
#     filepath = DATA_DIR / csv_file
    
#     if not filepath.exists():
#         logger.error(f"Platforms CSV file not found: {filepath}")
#         return False
    
#     try:
#         supabase = get_supabase_client()
        
#         # Read CSV file
#         platforms_data = []
#         with open(filepath, 'r', encoding='utf-8') as f:
#             reader = csv.DictReader(f)
#             for row in reader:
#                 # Map CSV columns to database columns
#                 platform = {
#                     'id': row.get('id'),
#                     'name': row.get('name'),
#                     'base_url': row.get('base_url'),
#                     'slug': row.get('slug'),
#                     'source_type': row.get('source_type', 'scraper')
#                 }
#                 platforms_data.append(platform)
        
#         if not platforms_data:
#             logger.warning("No platform data found in CSV")
#             return False
        
#         # Insert or update platforms (upsert)
#         logger.info(f"Uploading {len(platforms_data)} platforms to database...")
        
#         response = supabase.table('platforms').upsert(
#             platforms_data,
#             on_conflict='slug'  # Update if slug already exists
#         ).execute()
        
#         logger.info(f"Successfully uploaded {len(platforms_data)} platforms")
#         return True
        
#     except Exception as e:
#         logger.error(f"Error uploading platforms: {e}")
#         return False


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
                
                # Parse size fields based on platform
                if csv_file == 'remax_malta_listings.csv' or csv_file == 'benestates_listings.csv':
                    # For RE/MAX Malta, use internal_area, external_area, plot_size
                    try:
                        size_internal_m2 = float(row.get('internal_area')) if row.get('internal_area') and str(row.get('internal_area')).strip() and str(row.get('internal_area')).replace('.', '').isdigit() else None
                    except (ValueError, TypeError):
                        size_internal_m2 = None
                    
                    try:
                        size_external_m2 = float(row.get('external_area')) if row.get('external_area') and str(row.get('external_area')).strip() and str(row.get('external_area')).replace('.', '').isdigit() else None
                    except (ValueError, TypeError):
                        size_external_m2 = None
                    
                    try:
                        plot_m2 = float(row.get('plot_size')) if row.get('plot_size') and str(row.get('plot_size')).strip() and str(row.get('plot_size')).replace('.', '').isdigit() else None
                    except (ValueError, TypeError):
                        plot_m2 = None
                else:
                    # For other platforms, use size field for internal_area only
                    try:
                        size_internal_m2 = float(row.get('size')) if row.get('size') and str(row.get('size')).strip() and str(row.get('size')).replace('.', '').isdigit() else None
                    except (ValueError, TypeError):
                        size_internal_m2 = None
                    
                    size_external_m2 = None
                    plot_m2 = None
                
                # Parse scraped_at timestamp and convert to ISO string
                scraped_at = None
                if row.get('scraped_at'):
                    try:
                        parsed_datetime = datetime.fromisoformat(row.get('scraped_at'))
                        scraped_at = parsed_datetime.isoformat()  # Convert to ISO string for JSON serialization
                    except ValueError:
                        scraped_at = None
                
                # Skip listings without a price (required field)
                if price is None:
                    logger.warning(f"Skipping listing {row.get('external_id', 'unknown')} - no price available")
                    continue
                
                # Map CSV columns to database columns
                listing = {
                    'platform_id': platform_id,
                    # 'external_id': row.get('ref') or str(uuid.uuid4()),  # Use ref as external_id, fallback to UUID
                    'external_id': row.get('external_id'),  # Use external_id as external_id, fallback to UUID
                    'external_url': row.get('listing_url'),
                    # 'country_code': 'MT',
                    'country_code': 'CY',
                    'region': row.get('location'),
                    'property_type': row.get('property_type').lower() if row.get('property_type') else None,
                    'bedrooms': bedrooms,
                    'bathrooms': bathrooms,
                    'size_internal_m2': size_internal_m2,
                    'size_external_m2': size_external_m2,
                    'plot_m2': plot_m2,
                    'price': price,
                    'currency': row.get('currency', 'EUR'),
                    'title': row.get('title'),
                    'description': row.get('property_description'),
                    'image_urls': image_urls,
                    'contact_num': row.get('contact_num'),
                    'last_status_check_at': scraped_at,
                    'last_detail_refresh_at': scraped_at,
                    'last_checked_at': scraped_at
                }
                
                # Debug logging for numeric fields
                logger.debug(f"Listing {row.get('external_id')}: price={price}, size_internal={size_internal_m2}, size_external={size_external_m2}, plot={plot_m2}")
                
                # Check for values that will cause overflow (NUMERIC(4,1) max = 999.9)
                # overflow_fields = []
                # if price is not None and price >= 1000:
                #     overflow_fields.append(f"price={price}")
                # if size_internal_m2 is not None and size_internal_m2 >= 1000:
                #     overflow_fields.append(f"size_internal_m2={size_internal_m2}")
                # if size_external_m2 is not None and size_external_m2 >= 1000:
                #     overflow_fields.append(f"size_external_m2={size_external_m2}")
                # if plot_m2 is not None and plot_m2 >= 1000:
                #     overflow_fields.append(f"plot_m2={plot_m2}")
                
                # if overflow_fields:
                #     logger.warning(f"Listing {row.get('external_id')} has values that may cause overflow: {', '.join(overflow_fields)}")
                
                # Remove None values for optional fields only (keep price since it's required)
                listing = {k: v for k, v in listing.items() if v is not None or k == 'price'}
                
                listings_data.append(listing)
        
        if not listings_data:
            logger.warning("No listing data found in CSV")
            return False
        
        # Insert listings (upsert to avoid duplicates)
        logger.info(f"Uploading {len(listings_data)} listings to database...")
        
        # Process in batches to avoid hitting API limits
        batch_size = 100
        for i in range(0, len(listings_data), batch_size):
        # for i in range(0, 100, batch_size):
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
    # platforms_success = upload_platforms_csv('platforms.csv')
    # if not platforms_success:
    #     logger.error("Failed to upload platforms. Aborting.")
    #     return False
    
    # Then upload listings from various scrapers
    total_success = True
    
    for csv_file, platform_base_url in CSV_FILES_AND_PLATFORMS:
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
    # parser.add_argument('--platforms-only', action='store_true', help='Upload only platforms.csv')
    parser.add_argument('--listings-only', action='store_true', help='Upload only listings CSV files')
    
    args = parser.parse_args()
    
    if args.clear:
        logger.warning(" CLEARING ALL TABLES!")
        if input("Are you sure? Type 'yes' to confirm: ").lower() == 'yes':
            clear_all_tables()
        else:
            logger.info("Operation cancelled")
            exit()
    
    # if args.platforms_only:
    #     upload_platforms_csv()
    # elif args.listings_only:
    if args.listings_only:
        # Upload listings only
        for csv_file, platform_base_url in CSV_FILES_AND_PLATFORMS:
            if (DATA_DIR / csv_file).exists():
                upload_listings_csv(csv_file, platform_base_url)
    else:
        upload_all_csv_files()
