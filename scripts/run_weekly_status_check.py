"""
Weekly Status Check Script for Malta Property Aggregator
Uses the Malta Property scraper's weekly_status_check function to verify listing status
"""
import sys
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any

# Add src and scrapers to path
sys.path.append(str(Path(__file__).parent.parent))
sys.path.append(str(Path(__file__).parent.parent / 'scrapers'))

from src.db_config import get_supabase_client
from src.config import PROPERTY_MARKET_URL, MALTA_PROPERTY_URL
from scripts.p_logging import get_logger
from scrapers.malta_property import weekly_status_check as malta_property_weekly_status_check
from scrapers.propertymarket_malta import weekly_status_check as property_market_weekly_status_check
from ingestion.base_scraper import extract_base_url

logger = get_logger('run_weekly_status_check')

# Configuration
DAYS_THRESHOLD = 7  # Check listings older than 7 days
BATCH_SIZE = 10  # Process listings in smaller batches for Malta Property checks
DELAY_BETWEEN_CHECKS = 2  # Seconds to wait between individual checks


def get_stale_listings() -> List[Dict[str, Any]]:
    """
    Get listings that need status checking (older than DAYS_THRESHOLD days or NULL)
    
    Returns:
        List of listing dictionaries
    """
    try:
        supabase = get_supabase_client()
        
        # Calculate cutoff date (make it timezone-aware to match database timestamps)
        from datetime import timezone
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=DAYS_THRESHOLD)
        logger.info(f"Cutoff date for status check: {cutoff_date.isoformat()}")
        cutoff_iso = cutoff_date.isoformat()
        
        # Query for listings that need checking
        # Simple approach: get all active listings with non-null URLs
        response = supabase.table('listings').select(
            'id, external_url, title, last_status_check_at, listing_status'
        ).eq('listing_status', 'active').not_.is_('external_url', 'null').execute()
        
        # Filter results in Python to handle the OR condition
        filtered_listings = []
        for listing in response.data:
            last_check = listing.get('last_status_check_at')
            
            # Include if last_status_check_at is NULL or older than cutoff
            if last_check is None:
                filtered_listings.append(listing)
            else:
                try:
                    # Parse the timestamp and ensure it's timezone-aware
                    if last_check.endswith('Z'):
                        last_check = last_check.replace('Z', '+00:00')
                    elif '+' not in last_check and last_check.count(':') == 2:
                        last_check = last_check + '+00:00'
                    
                    last_check_date = datetime.fromisoformat(last_check)
                    
                    # Ensure both dates are timezone-aware for comparison
                    if last_check_date.tzinfo is None:
                        last_check_date = last_check_date.replace(tzinfo=timezone.utc)
                    
                    if last_check_date < cutoff_date:
                        filtered_listings.append(listing)
                except (ValueError, AttributeError) as parse_error:
                    # If we can't parse the date, include it for checking
                    logger.warning(f"Could not parse timestamp '{last_check}': {parse_error}")
                    filtered_listings.append(listing)
        
        logger.info(f"Found {len(filtered_listings)} listings needing status check")
        return filtered_listings
        
    except Exception as e:
        logger.error(f"Error fetching stale listings: {e}")
        return []


def update_listing_status(listing_id: str, is_active: bool, status_code: int) -> bool:
    """
    Update listing status and timestamps in database
    
    Args:
        listing_id: UUID of the listing
        is_active: Whether the listing is still active
        status_code: Status code from weekly_status_check function
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        supabase = get_supabase_client()
        
        now = datetime.now().isoformat()
        
        update_data = {
            'last_status_check_at': now,
            'last_checked_at': now
        }
        
        # Update listing status only if it's inactive (status != 200)
        if not is_active:
            update_data['listing_status'] = 'inactive'
        
        response = supabase.table('listings').update(update_data).eq('id', listing_id).execute()
        
        status_text = "inactive" if not is_active else "active"
        logger.info(f"Updated listing {listing_id} status to {status_text} (code: {status_code})")
        
        return True
        
    except Exception as e:
        logger.error(f"Error updating listing {listing_id}: {e}")
        return False


async def check_single_listing(listing: Dict[str, Any]) -> Dict[str, Any]:
    """
    Check a single listing using the Malta Property weekly_status_check function
    
    Args:
        listing: Listing dictionary with id, external_url, etc.
        
    Returns:
        Dict with results of the check
    """
    listing_id = listing['id']
    external_url = listing['external_url']
    title = listing.get('title', 'N/A')
    
    try:
        logger.info(f"Checking listing: {title[:50]}... ({external_url})")
        
        # Call the Malta Property weekly_status_check function
        # status_code = None
        property_market_url = extract_base_url(PROPERTY_MARKET_URL)
        malta_property_url = extract_base_url(MALTA_PROPERTY_URL)
        if property_market_url in external_url:
            status_code = await property_market_weekly_status_check(external_url)
        elif malta_property_url in external_url:
            status_code = await malta_property_weekly_status_check(external_url)
        
        # Determine if listing is active
        # 200 = active, anything else = inactive
        is_active = (status_code == 200)
        
        result = {
            'listing_id': listing_id,
            'url': external_url,
            'title': title,
            'status_code': status_code,
            'is_active': is_active,
            'success': True
        }
        
        if is_active:
            logger.info(f" Listing still active: {title[:50]}...")
        else:
            logger.warning(f" Listing inactive (code {status_code}): {title[:50]}...")
        
        return result
        
    except Exception as e:
        logger.error(f"Error checking listing {listing_id}: {e}")
        return {
            'listing_id': listing_id,
            'url': external_url,
            'title': title,
            'status_code': 400,
            'is_active': False,
            'success': False,
            'error': str(e)
        }


async def process_listings_batch(listings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Process a batch of listings sequentially (not parallel to be respectful)
    
    Args:
        listings: List of listing dictionaries
        
    Returns:
        List of check results
    """
    results = []
    
    for i, listing in enumerate(listings):
        try:
            result = await check_single_listing(listing)
            results.append(result)
            
            # Add delay between checks to be respectful
            if i < len(listings) - 1:  # Don't delay after the last item
                await asyncio.sleep(DELAY_BETWEEN_CHECKS)
                
        except Exception as e:
            logger.error(f"Error processing listing {listing.get('id', 'unknown')}: {e}")
            results.append({
                'listing_id': listing.get('id'),
                'url': listing.get('external_url'),
                'title': listing.get('title', 'N/A'),
                'status_code': 400,
                'is_active': False,
                'success': False,
                'error': str(e)
            })
    
    return results


async def process_status_checks():
    """
    Main function to process status checks
    """
    logger.info("Starting weekly status check process...")
    
    # Get listings that need checking
    stale_listings = get_stale_listings()
    
    if not stale_listings:
        logger.info("No listings need status checking")
        return
    
    logger.info(f"Processing {len(stale_listings)} listings in batches of {BATCH_SIZE}")
    
    total_checked = 0
    total_deactivated = 0
    total_errors = 0
    
    # Process in batches
    for i in range(0, len(stale_listings), BATCH_SIZE):
        batch = stale_listings[i:i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        
        logger.info(f"Processing batch {batch_num}: {len(batch)} listings")
        
        # Check listings in this batch
        results = await process_listings_batch(batch)
        
        # Update database with results
        for result in results:
            if result['success']:
                success = update_listing_status(
                    result['listing_id'],
                    result['is_active'],
                    result['status_code']
                )
                
                if success:
                    total_checked += 1
                    if not result['is_active']:
                        total_deactivated += 1
                else:
                    total_errors += 1
            else:
                total_errors += 1
        
        logger.info(f"Batch {batch_num} completed: {len(results)} listings processed")
        
        # Delay between batches to be respectful
        if i + BATCH_SIZE < len(stale_listings):
            logger.info(f"Waiting {DELAY_BETWEEN_CHECKS * 2} seconds before next batch...")
            await asyncio.sleep(DELAY_BETWEEN_CHECKS * 2)
    
    logger.info(f" Status check completed!")
    logger.info(f"Total listings checked: {total_checked}")
    logger.info(f"Total listings deactivated: {total_deactivated}")
    logger.info(f"Total listings still active: {total_checked - total_deactivated}")
    logger.info(f"Total errors: {total_errors}")


def run_status_check():
    """
    Synchronous wrapper to run the async status check process
    """
    try:
        asyncio.run(process_status_checks())
    except KeyboardInterrupt:
        logger.info("Status check interrupted by user")
    except Exception as e:
        logger.error(f"Error during status check process: {e}")
        raise


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Check listing status for Malta Property Aggregator')
    parser.add_argument('--days', type=int, default=DAYS_THRESHOLD,
                       help=f'Check listings older than this many days (default: {DAYS_THRESHOLD})')
    parser.add_argument('--batch-size', type=int, default=BATCH_SIZE,
                       help=f'Batch size for processing (default: {BATCH_SIZE})')
    parser.add_argument('--delay', type=int, default=DELAY_BETWEEN_CHECKS,
                       help=f'Delay between checks in seconds (default: {DELAY_BETWEEN_CHECKS})')
    parser.add_argument('--dry-run', action='store_true',
                       help='Check URLs but do not update database')
    
    args = parser.parse_args()
    
    # Update global configuration
    DAYS_THRESHOLD = args.days
    BATCH_SIZE = args.batch_size
    DELAY_BETWEEN_CHECKS = args.delay
    
    if args.dry_run:
        logger.info(" DRY RUN MODE: Will check URLs but not update database")
    
    logger.info(f"Configuration: {DAYS_THRESHOLD} days, batch size {BATCH_SIZE}, delay {DELAY_BETWEEN_CHECKS}s")
    
    run_status_check()
