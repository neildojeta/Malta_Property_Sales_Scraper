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
sys.path.append(str(Path(__file__).parent.parent / 'scrapers' / 'malta_scrapers'))

from src.db_config import get_supabase_client
from src.config import (
    PROPERTY_MARKET_URL, MALTA_PROPERTY_URL, DHALIA_URL,
    BENESTATES_URL, FRANK_SALT_URL, REMAX_URL
)
from scripts.p_logging import get_logger
from scrapers.malta_scrapers._1_dhalia import weekly_status_check as dhalia_weekly_status_check
from scrapers.malta_scrapers._2_benestates import weekly_status_check as benestates_weekly_status_check
from scrapers.malta_scrapers._3_frank_salt_workers import weekly_status_check as frank_salt_weekly_status_check
from scrapers.malta_scrapers._4_malta_property import weekly_status_check as malta_property_weekly_status_check
from scrapers.malta_scrapers._5_propertymarket_malta import weekly_status_check as property_market_weekly_status_check
from scrapers.malta_scrapers._6_remax_malta import weekly_status_check as remax_weekly_status_check
from ingestion.base_scraper import extract_base_url

logger = get_logger('run_weekly_status_check')

# Configuration
DAYS_THRESHOLD = 7  # Check listings older than 7 days
BATCH_SIZE = 20  # Process listings in smaller batches for Malta Property checks
DELAY_BETWEEN_CHECKS = 1  # Seconds to wait between individual checks


def get_stale_listings() -> List[Dict[str, Any]]:
    """
    Get listings that need status checking (older than DAYS_THRESHOLD days or NULL)
    Only for listings from supported scrapers (Property Market, Malta Property)
    
    Returns:
        List of listing dictionaries
    """
    try:
        supabase = get_supabase_client()
        
        # Calculate cutoff date (make it timezone-aware to match database timestamps)
        from datetime import timezone
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=DAYS_THRESHOLD)
        logger.info(f"Cutoff date for status check: {cutoff_date.isoformat()}")
        
        # Extract base URLs for all supported Malta scrapers
        supported_domains = {
            'dhalia': extract_base_url(DHALIA_URL),
            'benestates': extract_base_url(BENESTATES_URL),
            'frank_salt': extract_base_url(FRANK_SALT_URL),
            'malta_property': extract_base_url(MALTA_PROPERTY_URL),
            'property_market': extract_base_url(PROPERTY_MARKET_URL),
            'remax': extract_base_url(REMAX_URL)
        }
        
        logger.info(f"Supported domains configured:")
        for name, domain in supported_domains.items():
            logger.info(f"  {name}: {domain}")
        
        # Query for active listings with non-null URLs (fetch ALL with pagination)
        logger.info("\nFetching all active listings from database...")
        all_listings = []
        page_size = 1000
        offset = 0
        
        while True:
            response = supabase.table('listings').select(
                'id, external_url, title, last_status_check_at, listing_status'
            ).eq('listing_status', 'active').not_.is_('external_url', 'null').range(offset, offset + page_size - 1).execute()
            
            if not response.data:
                break
            
            all_listings.extend(response.data)
            offset += page_size
            
            if len(response.data) < page_size:
                break  # Last page
            
            if offset % 10000 == 0:
                logger.info(f"  Fetched {offset} listings so far...")
        
        logger.info(f"Total active listings with URLs: {len(all_listings)}")
        
        # Debug: Show sample of URLs from database to verify format
        if all_listings:
            logger.info(f"\nSample URLs from database (first 10):")
            for i, listing in enumerate(all_listings[:10], 1):
                logger.info(f"  {i}. {listing.get('external_url', 'NO URL')[:100]}")
        
        # Filter results in Python to:
        # 1. Only include supported domains
        # 2. Check if last_status_check_at is NULL or older than cutoff
        filtered_listings = []
        skipped_unsupported = 0
        skipped_recent_check = 0
        null_check_count = 0
        old_check_count = 0
        
        for listing in all_listings:
            external_url = listing.get('external_url', '')
            
            # Check if URL is from any supported scraper
            is_supported = any(domain in external_url for domain in supported_domains.values())
            if not is_supported:
                skipped_unsupported += 1
                continue  # Skip unsupported domains
            
            last_check = listing.get('last_status_check_at')
            
            # Include if last_status_check_at is NULL or older than cutoff
            if last_check is None:
                filtered_listings.append(listing)
                null_check_count += 1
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
                        old_check_count += 1
                    else:
                        skipped_recent_check += 1
                except (ValueError, AttributeError) as parse_error:
                    # If we can't parse the date, include it for checking
                    logger.warning(f"Could not parse timestamp '{last_check}': {parse_error}")
                    filtered_listings.append(listing)
        
        logger.info(f"\nFiltering results:")
        logger.info(f"  Skipped {skipped_unsupported} unsupported domains")
        logger.info(f"  Skipped {skipped_recent_check} recently checked")
        logger.info(f"  Found {null_check_count} with NULL last_status_check_at")
        logger.info(f"  Found {old_check_count} with old last_status_check_at")
        logger.info(f"  TOTAL to check: {len(filtered_listings)}")
        
        # Debug: Show sample of supported domains found
        if filtered_listings:
            sample_domains = {}
            for listing in filtered_listings:
                url = listing.get('external_url', '')
                for name, domain in supported_domains.items():
                    if domain in url:
                        sample_domains[name] = sample_domains.get(name, 0) + 1
                        break
            logger.info(f"\nDomain distribution in filtered listings:")
            for name, count in sorted(sample_domains.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {name}: {count} listings")
        else:
            logger.warning("\n⚠️  NO LISTINGS FOUND - Checking if domains match...")
            # Show some unsupported URLs as examples
            unsupported_examples = []
            for listing in response.data[:20]:
                url = listing.get('external_url', '')
                is_supported = any(domain in url for domain in supported_domains.values())
                if not is_supported:
                    unsupported_examples.append(url)
                    if len(unsupported_examples) >= 5:
                        break
            
            if unsupported_examples:
                logger.warning("Sample of unsupported URLs:")
                for url in unsupported_examples:
                    logger.warning(f"  - {url[:100]}")
        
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


async def process_listings_batch(listings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Process a batch of listings in parallel using the appropriate scraper's status check function
    All scrapers now support batch processing with shared browser context
    
    Args:
        listings: List of listing dictionaries
        
    Returns:
        List of check results
    """
    results = []
    
    try:
        # Define domain mappings with their base URLs and status check functions
        # All scrapers now support batch processing
        scraper_config = {
            'dhalia': {
                'base': extract_base_url(DHALIA_URL),
                'checker': dhalia_weekly_status_check
            },
            'benestates': {
                'base': extract_base_url(BENESTATES_URL),
                'checker': benestates_weekly_status_check
            },
            'frank_salt': {
                'base': extract_base_url(FRANK_SALT_URL),
                'checker': frank_salt_weekly_status_check
            },
            'malta_property': {
                'base': extract_base_url(MALTA_PROPERTY_URL),
                'checker': malta_property_weekly_status_check
            },
            'property_market': {
                'base': extract_base_url(PROPERTY_MARKET_URL),
                'checker': property_market_weekly_status_check
            },
            'remax': {
                'base': extract_base_url(REMAX_URL),
                'checker': remax_weekly_status_check
            }
        }
        
        # Separate listings by scraper
        scraper_listings = {key: [] for key in scraper_config.keys()}
        
        for listing in listings:
            url = listing['external_url']
            for scraper_name, config in scraper_config.items():
                if config['base'] in url:
                    scraper_listings[scraper_name].append(listing)
                    break
        
        # Log distribution
        counts = {name: len(listings) for name, listings in scraper_listings.items() if listings}
        logger.info(f"Checking listings: {counts}")
        
        # Process all scrapers in parallel - all now use batch processing
        status_results = {}
        tasks = []
        task_scrapers = []
        
        for scraper_name, config in scraper_config.items():
            listings_for_scraper = scraper_listings[scraper_name]
            if not listings_for_scraper:
                continue
            
            # All scrapers now accept list of URLs and return dict
            urls = [l['external_url'] for l in listings_for_scraper]
            tasks.append(config['checker'](urls))
            task_scrapers.append(scraper_name)
        
        # Wait for all checks to complete
        if tasks:
            check_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Process results - all return dict now
            for idx, result in enumerate(check_results):
                scraper_name = task_scrapers[idx]
                
                if isinstance(result, Exception):
                    logger.error(f"Error in {scraper_name}: {result}")
                    continue
                
                if isinstance(result, dict):
                    # Batch result from scraper
                    status_results.update(result)
        
        # Map results back to listings
        for listing in listings:
            url = listing['external_url']
            status_code = status_results.get(url, 404)
            is_active = (status_code == 200)
            
            title = listing.get('title', 'N/A')
            
            result = {
                'listing_id': listing['id'],
                'url': url,
                'title': title,
                'status_code': status_code,
                'is_active': is_active,
                'success': True
            }
            
            if is_active:
                logger.info(f"✓ Listing still active: {title[:50]}...")
            else:
                logger.warning(f"✗ Listing inactive (code {status_code}): {title[:50]}...")
            
            results.append(result)
            
    except Exception as e:
        logger.error(f"Error processing batch: {e}")
        # Return error results for all listings in batch
        for listing in listings:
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
