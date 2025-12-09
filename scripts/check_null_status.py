"""
Quick script to check how many listings have NULL last_status_check_at
"""
import sys
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlparse
from collections import defaultdict

# Add src to path
sys.path.append(str(Path(__file__).parent.parent))

from src.db_config import get_supabase_client
from src.config import (
    PROPERTY_MARKET_URL, MALTA_PROPERTY_URL, DHALIA_URL,
    BENESTATES_URL, FRANK_SALT_URL, REMAX_URL
)
from scripts.p_logging import get_logger
from ingestion.base_scraper import extract_base_url

logger = get_logger('check_null_status')


def check_null_status():
    """Check for NULL last_status_check_at in listings table"""
    try:
        supabase = get_supabase_client()
        
        # Calculate cutoff date (7 days ago)
        from datetime import timezone
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=7)
        logger.info(f"Cutoff date (7 days ago): {cutoff_date.isoformat()}")
        logger.info("")
        
        # Get total active listings (fetch ALL data with pagination)
        logger.info("Fetching all active listings from database...")
        all_active_data = []
        page_size = 1000
        offset = 0
        
        while True:
            response = supabase.table('listings').select(
                'id, external_url, last_status_check_at, listing_status'
            ).eq('listing_status', 'active').range(offset, offset + page_size - 1).execute()
            
            if not response.data:
                break
            
            all_active_data.extend(response.data)
            offset += page_size
            
            if len(response.data) < page_size:
                break  # Last page
            
            if offset % 10000 == 0:
                logger.info(f"  Fetched {offset} listings so far...")
        
        logger.info(f"Total active listings: {len(all_active_data)}")
        
        # Create a mock response object to maintain compatibility
        class MockResponse:
            def __init__(self, data):
                self.data = data
        
        all_active = MockResponse(all_active_data)
        
        # Get listings with NULL last_status_check_at (filter from all_active)
        null_checks_data = [l for l in all_active.data if l.get('last_status_check_at') is None]
        null_checks = MockResponse(null_checks_data)
        
        logger.info(f"Active listings with NULL last_status_check_at: {len(null_checks.data)}")
        
        # Get listings with last_status_check_at older than 7 days (filter from all_active)
        older_than_7_days_data = []
        for l in all_active.data:
            last_check = l.get('last_status_check_at')
            if last_check:
                try:
                    if last_check.endswith('Z'):
                        last_check = last_check.replace('Z', '+00:00')
                    last_check_date = datetime.fromisoformat(last_check)
                    if last_check_date.tzinfo is None:
                        last_check_date = last_check_date.replace(tzinfo=timezone.utc)
                    if last_check_date < cutoff_date:
                        older_than_7_days_data.append(l)
                except:
                    pass
        
        older_than_7_days = MockResponse(older_than_7_days_data)
        
        logger.info(f"Active listings with last_status_check_at older than 7 days: {len(older_than_7_days.data)}")
        
        # Get listings with non-NULL last_status_check_at (filter from all_active)
        non_null_checks_data = [l for l in all_active.data if l.get('last_status_check_at') is not None]
        non_null_checks = MockResponse(non_null_checks_data)
        
        logger.info(f"Active listings with non-NULL last_status_check_at: {len(non_null_checks.data)}")
        
        # Calculate total needing status check (NULL + older than 7 days)
        total_needing_check = len(null_checks.data) + len(older_than_7_days.data)
        logger.info(f"\nTotal needing status check (NULL + older than 7 days): {total_needing_check}")
        
        # Analyze by domain/base URL
        logger.info(f"\n{'='*70}")
        logger.info(f"COMPARISON: Config URLs vs Database URLs")
        logger.info(f"{'='*70}")
        
        # Extract configured base URLs
        config_domains = {
            'dhalia': extract_base_url(DHALIA_URL),
            'benestates': extract_base_url(BENESTATES_URL),
            'frank_salt': extract_base_url(FRANK_SALT_URL),
            'malta_property': extract_base_url(MALTA_PROPERTY_URL),
            'property_market': extract_base_url(PROPERTY_MARKET_URL),
            'remax': extract_base_url(REMAX_URL)
        }
        
        logger.info("\nConfigured base URLs in config.py:")
        for name, base_url in sorted(config_domains.items()):
            logger.info(f"  {name}: {base_url}")
        
        # Create config_set early for comparisons
        config_set = set(config_domains.values())
        
        # Get unique base URLs from database
        db_domains = set()
        if all_active.data:
            for listing in all_active.data:
                url = listing.get('external_url', '')
                if url:
                    base_url = extract_base_url(url)
                    db_domains.add(base_url)
        
        logger.info(f"\nUnique base URLs found in database ({len(db_domains)} total):")
        for base_url in sorted(db_domains):
            logger.info(f"  {base_url}")
        
        # Debug: Show sample URLs and their extracted base URLs
        logger.info(f"\nDEBUG - Sample URL extractions (first 10):")
        if all_active.data:
            for i, listing in enumerate(all_active.data[:10], 1):
                url = listing.get('external_url', '')
                base_url = extract_base_url(url) if url else 'NO URL'
                logger.info(f"  {i}. Full URL: {url[:80]}")
                logger.info(f"     Base URL: {base_url}")
                logger.info(f"     In config?: {base_url in config_set}")
                logger.info("")
        
        # Check for matches and mismatches
        config_set = set(config_domains.values())
        matches = config_set & db_domains
        db_only = db_domains - config_set
        config_only = config_set - db_domains
        
        logger.info(f"\n✓ MATCHING (in both config and database): {len(matches)}")
        for url in sorted(matches):
            # Find config name
            config_name = [name for name, base in config_domains.items() if base == url][0]
            logger.info(f"  {url} ({config_name})")
        
        if db_only:
            logger.info(f"\n⚠ IN DATABASE BUT NOT IN CONFIG: {len(db_only)}")
            for url in sorted(db_only):
                logger.info(f"  {url}")
        
        if config_only:
            logger.info(f"\n⚠ IN CONFIG BUT NOT IN DATABASE: {len(config_only)}")
            for url in sorted(config_only):
                # Find config name
                config_name = [name for name, base in config_domains.items() if base == url][0]
                logger.info(f"  {url} ({config_name})")
        
        logger.info(f"\n{'='*70}")
        logger.info(f"BREAKDOWN BY DOMAIN (FILTERED: Config URLs only):")
        logger.info(f"{'='*70}")
        
        # Group NULL checks by domain (only config domains)
        null_by_domain = defaultdict(int)
        if null_checks.data:
            for listing in null_checks.data:
                url = listing.get('external_url', '')
                if url:
                    base_url = extract_base_url(url)
                    # Only count if it's in config
                    if base_url in config_set:
                        null_by_domain[base_url] += 1
        
        # Group older than 7 days by domain (only config domains)
        old_by_domain = defaultdict(int)
        if older_than_7_days.data:
            for listing in older_than_7_days.data:
                url = listing.get('external_url', '')
                if url:
                    base_url = extract_base_url(url)
                    # Only count if it's in config
                    if base_url in config_set:
                        old_by_domain[base_url] += 1
        
        # Group all active by domain (only config domains)
        all_by_domain = defaultdict(int)
        if all_active.data:
            for listing in all_active.data:
                url = listing.get('external_url', '')
                if url:
                    base_url = extract_base_url(url)
                    # Only count if it's in config
                    if base_url in config_set:
                        all_by_domain[base_url] += 1
        
        logger.info(f"\nDEBUG - all_by_domain counts: {dict(all_by_domain)}")
        logger.info(f"DEBUG - null_by_domain counts: {dict(null_by_domain)}")
        logger.info(f"DEBUG - old_by_domain counts: {dict(old_by_domain)}")
        logger.info(f"DEBUG - config_set: {config_set}")
        
        # Display breakdown for configured domains only
        total_filtered_active = 0
        total_filtered_null = 0
        total_filtered_old = 0
        
        for config_name, domain in sorted(config_domains.items()):
            total = all_by_domain.get(domain, 0)
            null_count = null_by_domain.get(domain, 0)
            old_count = old_by_domain.get(domain, 0)
            needing_check = null_count + old_count
            
            total_filtered_active += total
            total_filtered_null += null_count
            total_filtered_old += old_count
            
            if total > 0:  # Only show domains that have listings
                logger.info(f"\n{config_name.upper()} - {domain}")
                logger.info(f"  Total active: {total}")
                logger.info(f"  NULL last_status_check_at: {null_count} ({null_count/total*100 if total > 0 else 0:.1f}%)")
                logger.info(f"  Older than 7 days: {old_count} ({old_count/total*100 if total > 0 else 0:.1f}%)")
                logger.info(f"  --> Need check: {needing_check} ({needing_check/total*100 if total > 0 else 0:.1f}%)")
            else:
                logger.info(f"\n{config_name.upper()} - {domain}")
                logger.info(f"  No listings found")
        
        logger.info(f"\n{'='*70}")
        logger.info(f"FILTERED TOTALS (Config URLs only):")
        logger.info(f"  Total active listings: {total_filtered_active}")
        logger.info(f"  With NULL last_status_check_at: {total_filtered_null} ({total_filtered_null/total_filtered_active*100 if total_filtered_active > 0 else 0:.1f}%)")
        logger.info(f"  With older than 7 days: {total_filtered_old} ({total_filtered_old/total_filtered_active*100 if total_filtered_active > 0 else 0:.1f}%)")
        logger.info(f"  --> TOTAL NEEDING CHECK: {total_filtered_null + total_filtered_old} ({(total_filtered_null + total_filtered_old)/total_filtered_active*100 if total_filtered_active > 0 else 0:.1f}%)")
        logger.info(f"{'='*70}")
        
        # Show sample of NULL records
        if null_checks.data:
            logger.info(f"\nSample of listings with NULL last_status_check_at:")
            for i, listing in enumerate(null_checks.data[:10], 1):
                logger.info(f"  {i}. ID: {listing['id']}")
                logger.info(f"     URL: {listing['external_url']}")
                logger.info(f"     Status: {listing['listing_status']}")
                logger.info(f"     last_status_check_at: {listing['last_status_check_at']}")
                logger.info("")
        
        # Show sample of older than 7 days records
        if older_than_7_days.data:
            logger.info(f"\nSample of listings with last_status_check_at older than 7 days:")
            for i, listing in enumerate(older_than_7_days.data[:5], 1):
                logger.info(f"  {i}. ID: {listing['id']}")
                logger.info(f"     URL: {listing['external_url']}")
                logger.info(f"     last_status_check_at: {listing['last_status_check_at']}")
                logger.info("")
        
        # Show sample of non-NULL records
        if non_null_checks.data:
            logger.info(f"\nSample of listings with non-NULL last_status_check_at:")
            for i, listing in enumerate(non_null_checks.data[:5], 1):
                logger.info(f"  {i}. ID: {listing['id']}")
                logger.info(f"     URL: {listing['external_url']}")
                logger.info(f"     last_status_check_at: {listing['last_status_check_at']}")
                logger.info("")
        
        # Summary
        logger.info(f"\n{'='*70}")
        logger.info(f"SUMMARY:")
        logger.info(f"  Total active listings: {len(all_active.data)}")
        logger.info(f"  With NULL last_status_check_at: {len(null_checks.data)} ({len(null_checks.data)/len(all_active.data)*100 if len(all_active.data) > 0 else 0:.1f}%)")
        logger.info(f"  With last_status_check_at older than 7 days: {len(older_than_7_days.data)} ({len(older_than_7_days.data)/len(all_active.data)*100 if len(all_active.data) > 0 else 0:.1f}%)")
        logger.info(f"  --> TOTAL NEEDING CHECK: {total_needing_check} ({total_needing_check/len(all_active.data)*100 if len(all_active.data) > 0 else 0:.1f}%)")
        logger.info(f"  With non-NULL last_status_check_at: {len(non_null_checks.data)} ({len(non_null_checks.data)/len(all_active.data)*100 if len(all_active.data) > 0 else 0:.1f}%)")
        logger.info(f"{'='*70}")
        
    except Exception as e:
        logger.error(f"Error checking database: {e}", exc_info=True)


if __name__ == "__main__":
    logger.info("Checking listings table for NULL last_status_check_at...")
    check_null_status()
    logger.info("Check complete!")
