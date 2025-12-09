"""
Monthly Detail Refresh Script for Malta Property Aggregator
Refreshes property details for listings older than 30 days
"""
import sys
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse

# Add src and scrapers to path
sys.path.append(str(Path(__file__).parent.parent))
sys.path.append(str(Path(__file__).parent.parent / 'scrapers' / 'malta_scrapers'))

from src.db_config import get_supabase_client
from src.config import PROPERTY_MARKET_URL, MALTA_PROPERTY_URL
from scripts.p_logging import get_logger
from scrapers.malta_scrapers._5_propertymarket_malta import monthly_detail_refresh as property_market_monthly_detail_refresh
from scrapers.malta_scrapers._4_malta_property import monthly_detail_refresh as malta_property_monthly_detail_refresh

logger = get_logger('run_monthly_refresh')

# Configuration
DAYS_THRESHOLD = 30  # Refresh listings older than 30 days
BATCH_SIZE = 5  # Process listings in smaller batches for monthly refresh
DELAY_BETWEEN_CHECKS = 3  # Seconds to wait between individual refreshes


def extract_base_url(url: str) -> str:
    """
    Extract base URL from a full URL
    
    Args:
        url: Full URL
        
    Returns:
        str: Base URL (scheme + netloc)
    """
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def get_stale_listings() -> List[Dict[str, Any]]:
    """
    Get listings that need detail refresh (older than DAYS_THRESHOLD days or NULL)
    
    Returns:
        List of listing dictionaries
    """
    try:
        supabase = get_supabase_client()
        
        # Calculate cutoff date (make it timezone-aware)
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=DAYS_THRESHOLD)
        cutoff_iso = cutoff_date.isoformat()
        
        # Query for active listings that need detail refresh
        response = supabase.table('listings').select(
            'id, external_url, title, last_detail_refresh_at, listing_status'
        ).eq('listing_status', 'active').not_.is_('external_url', 'null').execute()
        
        # Filter results in Python to handle the OR condition
        filtered_listings = []
        for listing in response.data:
            last_refresh = listing.get('last_detail_refresh_at')
            
            # Include if last_detail_refresh_at is NULL or older than cutoff
            if last_refresh is None:
                filtered_listings.append(listing)
            else:
                try:
                    # Parse the timestamp and ensure it's timezone-aware
                    if last_refresh.endswith('Z'):
                        last_refresh = last_refresh.replace('Z', '+00:00')
                    elif '+' not in last_refresh and last_refresh.count(':') == 2:
                        last_refresh = last_refresh + '+00:00'
                    
                    last_refresh_date = datetime.fromisoformat(last_refresh)
                    
                    # Ensure timezone-aware for comparison
                    if last_refresh_date.tzinfo is None:
                        last_refresh_date = last_refresh_date.replace(tzinfo=timezone.utc)
                    
                    if last_refresh_date < cutoff_date:
                        filtered_listings.append(listing)
                except (ValueError, AttributeError) as parse_error:
                    # If we can't parse the date, include it for refresh
                    logger.warning(f"Could not parse timestamp '{last_refresh}': {parse_error}")
                    filtered_listings.append(listing)
        
        logger.info(f"Found {len(filtered_listings)} listings needing detail refresh")
        return filtered_listings
        
    except Exception as e:
        logger.error(f"Error fetching stale listings: {e}")
        return []


def update_listing_details(listing_id: str, updated_data: Dict[str, Any]) -> bool:
    """
    Update listing details in database
    
    Args:
        listing_id: UUID of the listing
        updated_data: Dictionary of fields to update
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        supabase = get_supabase_client()
        
        now = datetime.now(timezone.utc).isoformat()
        
        # Add refresh timestamps
        update_payload = {
            **updated_data,
            'last_detail_refresh_at': now,
            'last_checked_at': now
        }
        
        # Remove None values to avoid overwriting existing data with null
        update_payload = {k: v for k, v in update_payload.items() if v is not None}
        
        response = supabase.table('listings').update(update_payload).eq('id', listing_id).execute()
        
        logger.info(f"Updated listing {listing_id} with {len(update_payload)} fields")
        
        return True
        
    except Exception as e:
        logger.error(f"Error updating listing {listing_id}: {e}")
        return False


async def refresh_single_listing(listing: Dict[str, Any]) -> Dict[str, Any]:
    """
    Refresh a single listing using the appropriate scraper function
    
    Args:
        listing: Listing dictionary with id, external_url, etc.
        
    Returns:
        Dict with results of the refresh
    """
    listing_id = listing['id']
    external_url = listing['external_url']
    title = listing.get('title', 'N/A')
    
    try:
        logger.info(f"Refreshing listing: {title[:50]}... ({external_url})")
        
        # Determine which scraper to use based on URL
        property_market_url = extract_base_url(PROPERTY_MARKET_URL)
        malta_property_url = extract_base_url(MALTA_PROPERTY_URL)
        
        updated_data = None
        
        if property_market_url in external_url:
            logger.info(f"Using Property Market scraper for: {external_url}")
            updated_data = await property_market_monthly_detail_refresh(external_url)
        elif malta_property_url in external_url:
            logger.info(f"Using Malta Property scraper for: {external_url}")
            updated_data = await malta_property_monthly_detail_refresh(external_url)
        else:
            logger.warning(f"Unknown URL platform for: {external_url}")
            return {
                'listing_id': listing_id,
                'url': external_url,
                'title': title,
                'success': False,
                'error': 'Unknown platform'
            }
        
        if updated_data:
            # Process the updated data for database storage
            processed_data = {}
            
            # Handle standard fields
            standard_fields = [
                'title', 'price', 'currency', 'contact_num', 
                'description', 'external_url', 'size', 'bathrooms', 
                'bedrooms', 'location', 'property_type'
            ]
            
            for field in standard_fields:
                if field in updated_data:
                    processed_data[field] = updated_data[field]
            
            # Handle image_links (ensure it's properly formatted for JSONB)
            if 'image_links' in updated_data:
                try:
                    if isinstance(updated_data['image_links'], str):
                        # If it's already a JSON string, parse and re-encode to ensure valid format
                        image_list = json.loads(updated_data['image_links'])
                        processed_data['image_urls'] = image_list  # Note: database field is 'image_urls'
                    elif isinstance(updated_data['image_links'], list):
                        processed_data['image_urls'] = updated_data['image_links']
                except (json.JSONDecodeError, TypeError) as e:
                    logger.warning(f"Could not process image_links: {e}")
                    processed_data['image_urls'] = []
            
            # Handle numeric fields
            for field in ['bedrooms', 'bathrooms']:
                if field in updated_data and updated_data[field]:
                    try:
                        processed_data[field] = int(updated_data[field])
                    except (ValueError, TypeError):
                        logger.warning(f"Could not convert {field} to int: {updated_data[field]}")
            
            # Handle price
            if 'price' in updated_data and updated_data['price']:
                try:
                    # Remove commas and convert to float
                    price_str = str(updated_data['price']).replace(',', '')
                    processed_data['price'] = float(price_str)
                except (ValueError, TypeError):
                    logger.warning(f"Could not convert price to float: {updated_data['price']}")
            
            result = {
                'listing_id': listing_id,
                'url': external_url,
                'title': title,
                'updated_data': processed_data,
                'success': True
            }
            
            logger.info(f" Successfully refreshed listing: {title[:50]}...")
            
            return result
        else:
            logger.warning(f" No data returned for listing: {title[:50]}...")
            return {
                'listing_id': listing_id,
                'url': external_url,
                'title': title,
                'success': False,
                'error': 'No data returned from scraper'
            }
        
    except Exception as e:
        logger.error(f"Error refreshing listing {listing_id}: {e}")
        return {
            'listing_id': listing_id,
            'url': external_url,
            'title': title,
            'success': False,
            'error': str(e)
        }


async def process_listings_batch(listings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Process a batch of listings sequentially (not parallel to be respectful)
    
    Args:
        listings: List of listing dictionaries
        
    Returns:
        List of refresh results
    """
    results = []
    
    for i, listing in enumerate(listings):
        try:
            result = await refresh_single_listing(listing)
            results.append(result)
            
            # Add delay between refreshes to be respectful
            if i < len(listings) - 1:  # Don't delay after the last item
                await asyncio.sleep(DELAY_BETWEEN_CHECKS)
                
        except Exception as e:
            logger.error(f"Error processing listing {listing.get('id', 'unknown')}: {e}")
            results.append({
                'listing_id': listing.get('id'),
                'url': listing.get('external_url'),
                'title': listing.get('title', 'N/A'),
                'success': False,
                'error': str(e)
            })
    
    return results


async def process_monthly_refresh():
    """
    Main function to process monthly detail refresh
    """
    logger.info("Starting monthly detail refresh process...")
    
    # Get listings that need refreshing
    stale_listings = get_stale_listings()
    
    if not stale_listings:
        logger.info("No listings need detail refresh")
        return
    
    logger.info(f"Processing {len(stale_listings)} listings in batches of {BATCH_SIZE}")
    
    total_processed = 0
    total_updated = 0
    total_errors = 0
    
    # Process in batches
    for i in range(0, len(stale_listings), BATCH_SIZE):
        batch = stale_listings[i:i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        
        logger.info(f"Processing batch {batch_num}: {len(batch)} listings")
        
        # Refresh listings in this batch
        results = await process_listings_batch(batch)
        
        # Update database with results
        for result in results:
            total_processed += 1
            
            if result['success'] and 'updated_data' in result:
                success = update_listing_details(
                    result['listing_id'],
                    result['updated_data']
                )
                
                if success:
                    total_updated += 1
                else:
                    total_errors += 1
            else:
                total_errors += 1
                logger.warning(f"Failed to refresh: {result.get('error', 'Unknown error')}")
        
        logger.info(f"Batch {batch_num} completed: {len(results)} listings processed")
        
        # Delay between batches to be respectful
        if i + BATCH_SIZE < len(stale_listings):
            logger.info(f"Waiting {DELAY_BETWEEN_CHECKS * 2} seconds before next batch...")
            await asyncio.sleep(DELAY_BETWEEN_CHECKS * 2)
    
    logger.info(f" Monthly detail refresh completed!")
    logger.info(f"Total listings processed: {total_processed}")
    logger.info(f"Total listings updated: {total_updated}")
    logger.info(f"Total errors: {total_errors}")


def run_monthly_refresh():
    """
    Synchronous wrapper to run the async monthly refresh process
    """
    try:
        asyncio.run(process_monthly_refresh())
    except KeyboardInterrupt:
        logger.info("Monthly refresh interrupted by user")
    except Exception as e:
        logger.error(f"Error during monthly refresh process: {e}")
        raise


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Monthly detail refresh for Malta Property Aggregator')
    parser.add_argument('--days', type=int, default=DAYS_THRESHOLD,
                       help=f'Refresh listings older than this many days (default: {DAYS_THRESHOLD})')
    parser.add_argument('--batch-size', type=int, default=BATCH_SIZE,
                       help=f'Batch size for processing (default: {BATCH_SIZE})')
    parser.add_argument('--delay', type=int, default=DELAY_BETWEEN_CHECKS,
                       help=f'Delay between refreshes in seconds (default: {DELAY_BETWEEN_CHECKS})')
    parser.add_argument('--dry-run', action='store_true',
                       help='Refresh data but do not update database')
    
    args = parser.parse_args()
    
    # Update global configuration
    DAYS_THRESHOLD = args.days
    BATCH_SIZE = args.batch_size
    DELAY_BETWEEN_CHECKS = args.delay
    
    if args.dry_run:
        logger.info(" DRY RUN MODE: Will refresh data but not update database")
    
    logger.info(f"Configuration: {DAYS_THRESHOLD} days, batch size {BATCH_SIZE}, delay {DELAY_BETWEEN_CHECKS}s")
    
    run_monthly_refresh()
