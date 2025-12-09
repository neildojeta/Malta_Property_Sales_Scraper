"""
Malta Property scraper using Playwright
"""
import sys
import asyncio
import csv
import json
import re
from pathlib import Path
from datetime import datetime

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import MALTA_PROPERTY_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('malta_property')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)

def save_to_csv(data, filename='maltaproperty_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    
    # Check if file exists
    file_exists = filepath.exists()
    
    # Define a standard column order
    standard_columns = [
        'listing_url', 'external_id', 'location', 'title', 'property_type', 'bedrooms', 'bathrooms',
        'size', 'currency', 'price', 'property_description', 'contact_num', 'ref',
        'image_links', 'scraped_at'
    ]
    
    # Collect all unique keys from current data
    current_keys = set()
    for item in data:
        current_keys.update(item.keys())
    
    # Create fieldnames: only use standard columns that exist in current data
    fieldnames = []
    for col in standard_columns:
        if col in current_keys:
            fieldnames.append(col)
    
    if file_exists:
        # Append to existing file
        with open(filepath, 'a', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            for item in data:
                writer.writerow(item)
    else:
        # Create new file with headers
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            for item in data:
                writer.writerow(item)
    
    logger.info(f"Saved {len(data)} records to {filepath}")


def save_to_json(data, filename='maltaproperty_listings.json'):
    """Save property data to JSON file"""
    if not data:
        logger.warning("No data to save to JSON")
        return
    
    filepath = DATA_DIR / filename
    
    # Load existing data if file exists and append to it
    existing_data = []
    if filepath.exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            try:
                existing_data = json.load(f)
            except json.JSONDecodeError:
                existing_data = []  # Start fresh if file is corrupted
    
    # Append new data
    existing_data.extend(data)
    
    # Always overwrite the file with combined data
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(existing_data, f, indent=2, ensure_ascii=False)
    
    logger.info(f"Saved {len(data)} records to {filepath} (total: {len(existing_data)})")


def clear_data_files():
    """Clear existing CSV and JSON files at the start of a new run"""
    csv_file = DATA_DIR / 'maltaproperty_listings.csv'
    json_file = DATA_DIR / 'maltaproperty_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")


async def scrape_single_listing(context, listing_url, idx, listing_count):
    """
    Scrape a single property listing
    
    Args:
        context: Browser context to open new tabs
        listing_url: URL of the listing
        idx: Index of the listing
        listing_count: Total number of listings
    
    Returns:
        Property data dictionary or None if error
    """
    try:
        logger.info(f"Processing listing {idx + 1}/{listing_count}: {listing_url}")
        
        # Open new tab
        new_page = await context.new_page()
        
        try:
            await new_page.goto(listing_url, timeout=60000)
            await new_page.wait_for_load_state('domcontentloaded')
            await new_page.wait_for_timeout(2000)
            
            # Initialize property data
            property_data = {
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }
            
            # Extract raw HTML
            # try:
            #     property_data['raw_html'] = await new_page.content()
            #     logger.info("Raw HTML extracted successfully")
            # except Exception as e:
            #     logger.warning(f"Could not extract raw HTML: {e}")
            #     property_data['raw_html'] = None
            
            # Extract external_id from listing_url
            try:
                # Strip the base URL to get the path part
                # e.g., https://maltaproperty.com/property/sm-67769/apartment-with-sea-views/ -> property/sm-67769/apartment-with-sea-views
                if 'maltaproperty.com/' in listing_url:
                    property_data['external_id'] = listing_url.split('maltaproperty.com/')[1].rstrip('/')
                else:
                    property_data['external_id'] = listing_url
                logger.info(f"External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract external_id: {e}")
                property_data['external_id'] = listing_url
            
            # Extract title
            try:
                title_h1 = new_page.locator('div.page-title-wrap div.page-title h1')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Extract location, bedrooms, bathrooms, size from item-address
            try:
                address_div = new_page.locator('div.page-title div.item-address.mt-2')
                if await address_div.count() > 0:
                    spans = address_div.locator('span')
                    span_count = await spans.count()
                    
                    # 1st span - location
                    if span_count > 0:
                        property_data['location'] = (await spans.nth(0).inner_text()).strip()
                    
                    # 2nd-4th spans - check for bedrooms, bathrooms, size by looking at yellow-text content
                    for i in range(1, span_count):
                        span_element = spans.nth(i)
                        span_text = await span_element.inner_text()
                        # Get the span with yellow-text class inside this span
                        yellow_span = span_element.locator('span.yellow-text')
                        if await yellow_span.count() > 0:
                            yellow_text = (await yellow_span.inner_text()).strip()
                            # logger.info(f"Found detail: {yellow_text}")
                            
                            # Check what type of data this is based on yellow-text content
                            if "Bedrooms" in span_text:
                                # Get the number from the yellow span
                                property_data['bedrooms'] = yellow_text
                            elif "Bathrooms" in span_text:
                                # Get the number from the yellow span
                                property_data['bathrooms'] = yellow_text
                            elif "M2" in span_text:
                                # Get the size from the yellow span
                                property_data['size'] = f"{yellow_text}sqm"
            except Exception as e:
                logger.warning(f"Could not extract address details: {e}")
            
            # Extract ref and price
            try:
                price_wrap = new_page.locator('div.property-title-price-wrap')
                if await price_wrap.count() > 0:
                    # Reference
                    ref_span = price_wrap.locator('span.yellow-text')
                    if await ref_span.count() > 0:
                        property_data['ref'] = (await ref_span.inner_text()).strip()
                    
                    # Price (first span.price but not d-block large_price)
                    price_spans = price_wrap.locator('span.price:not(.d-block.large_price)')
                    if await price_spans.count() > 0:
                        price_text = (await price_spans.first.inner_text()).strip()
                        
                        # Handle price ranges like "€255,000 - €280,000" by taking the first price
                        if ' - ' in price_text:
                            price_text = price_text.split(' - ')[0].strip()
                        
                        # Extract currency and price (e.g., "€1,900,000")
                        match = re.match(r'([€$£])([\d,]+)', price_text)
                        if match:
                            currency_symbol = match.group(1)
                            # Convert currency symbol to code
                            if currency_symbol == '€':
                                property_data['currency'] = 'EUR'
                            elif currency_symbol == '$':
                                property_data['currency'] = 'USD'
                            elif currency_symbol == '£':
                                property_data['currency'] = 'GBP'
                            else:
                                property_data['currency'] = currency_symbol
                            property_data['price'] = match.group(2).replace(',', '')
                        else:
                            property_data['currency'] = None
                            property_data['price'] = price_text
            except Exception as e:
                logger.warning(f"Could not extract price details: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Extract property type (first li.property-overview-item)
            try:
                overview_item = new_page.locator('li.property-overview-item').first
                if await overview_item.count() > 0:
                    property_data['property_type'] = (await overview_item.inner_text()).strip()
            except Exception as e:
                logger.warning(f"Could not extract property type: {e}")
                property_data['property_type'] = None
            
            # Extract property description (all p tags inside third div.block-content-wrap)
            try:
                block_wraps = new_page.locator('div.block-content-wrap')
                if await block_wraps.count() >= 3:
                    desc_p_elements = block_wraps.nth(2).locator('p')
                    p_count = await desc_p_elements.count()
                    if p_count > 0:
                        descriptions = []
                        for i in range(p_count):
                            p_text = await desc_p_elements.nth(i).inner_text()
                            if p_text and p_text.strip():
                                descriptions.append(p_text.strip())
                        property_data['property_description'] = '\n'.join(descriptions) if descriptions else None
                    else:
                        property_data['property_description'] = None
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract description: {e}")
                property_data['property_description'] = None
            
            # Extract contact number from WhatsApp link
            try:
                whatsapp_btn = new_page.locator('a.btn.btn-secondary-outlined.whatsapp.w-100')
                if await whatsapp_btn.count() > 0:
                    href = await whatsapp_btn.get_attribute('href')
                    if href:
                        # Extract phone number from URL (e.g., phone=+35699113221)
                        phone_match = re.search(r'phone=([+\d]+)', href)
                        if phone_match:
                            property_data['contact_num'] = phone_match.group(1)
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Extract image links
            try:
                image_links = []
                
                # Get href from <a> class "d-block relative"
                d_block_links = new_page.locator('a.d-block.relative')
                d_block_count = await d_block_links.count()
                for i in range(d_block_count):
                    href = await d_block_links.nth(i).get_attribute('href')
                    if href and not href.startswith('data:'):
                        # Make absolute URL if relative
                        if not href.startswith('http'):
                            href = f"https://maltaproperty.com{href}"
                        image_links.append(href)
                
                # Get href from <a> elements inside div.single-slider-wrapper
                slider_links = new_page.locator('div.single-slider-wrapper a')
                slider_count = await slider_links.count()
                for i in range(slider_count):
                    href = await slider_links.nth(i).get_attribute('href')
                    if href and not href.startswith('data:'):
                        # Make absolute URL if relative
                        if not href.startswith('http'):
                            href = f"https://maltaproperty.com{href}"
                        image_links.append(href)
                
                # Remove duplicates and store as JSONB-compatible format
                unique_images = list(set(image_links))
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            logger.info(f"Successfully scraped listing {idx + 1}: {property_data.get('title', 'N/A')}")
            
            return property_data
            
        finally:
            # Close the listing page
            await new_page.close()
            
    except Exception as e:
        logger.error(f"Error scraping listing {idx + 1}: {e}", exc_info=True)
        return None


async def scrape_listing_details(page, context):
    """
    Scrape individual property listing details in parallel batches
    
    Args:
        page: The main page with search results
        context: Browser context to open new tabs
    
    Returns:
        List of property data dictionaries
    """
    properties_data = []
    
    # Get all property items
    property_items = page.locator('div.property-item.item.item-listing-wrap.card.col-12.col-sm-6.col-md-6.col-lg-4.col-xl-4.col-xxl-4')
    listing_count = await property_items.count()
    
    if listing_count == 0:
        logger.warning("No listings found")
        return properties_data
    
    logger.info(f"Found {listing_count} listings")
    
    # Extract all URLs first
    listing_urls = []
    for i in range(listing_count):
        item = property_items.nth(i)
        # Get the <a> tag inside h6.item-title
        title_link = item.locator('h6.item-title a')
        if await title_link.count() > 0:
            href = await title_link.get_attribute('href')
            if href:
                if not href.startswith('http'):
                    href = f"https://maltaproperty.com{href}"
                listing_urls.append(href)
    
    logger.info(f"Extracted {len(listing_urls)} listing URLs")
    
    # Process in batches of 15
    batch_size = 15
    for batch_start in range(0, len(listing_urls), batch_size):
        batch_end = min(batch_start + batch_size, len(listing_urls))
        logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {len(listing_urls)}")
        
        # Create tasks for current batch
        tasks = []
        for idx in range(batch_start, batch_end):
            task = scrape_single_listing(context, listing_urls[idx], idx, len(listing_urls))
            tasks.append(task)
        
        # Execute batch in parallel
        batch_results = await asyncio.gather(*tasks)
        
        # Add successful results to properties_data
        for result in batch_results:
            if result:
                properties_data.append(result)
        
        # Small delay between batches
        if batch_end < len(listing_urls):
            await asyncio.sleep(2)
    
    return properties_data


async def scrape_three_pages(context, page_numbers):
    """
    Scrape 3 pages simultaneously using separate browser pages
    
    Args:
        context: Browser context
        page_numbers: List of 3 page numbers to scrape
        
    Returns:
        Combined list of property data from all pages
    """
    tasks = []
    all_listings_data = []
    
    # Create tasks for each page
    for page_num in page_numbers:
        page_url = f"https://maltaproperty.com/for-sale/page/{page_num}/"
        task = scrape_single_page(context, page_url, page_num)
        tasks.append(task)
    
    # Execute all pages in parallel
    page_results = await asyncio.gather(*tasks)
    
    # Combine results from all pages
    for result in page_results:
        if result:
            all_listings_data.extend(result)
    
    return all_listings_data


async def scrape_single_page(context, page_url, page_num):
    """
    Scrape a single page by URL
    
    Args:
        context: Browser context
        page_url: Full URL of the page to scrape
        page_num: Page number for logging
        
    Returns:
        List of property data from the page
    """
    try:
        logger.info(f"Scraping page {page_num}: {page_url}")
        
        # Create new page
        page = await context.new_page()
        
        try:
            await page.goto(page_url, timeout=60000)
            await page.wait_for_load_state('domcontentloaded')
            await page.wait_for_timeout(2000)
            
            # Scrape listings on this page
            listings_data = await scrape_listing_details(page, context)
            logger.info(f"Page {page_num} scraped: {len(listings_data)} listings")
            
            return listings_data
            
        finally:
            await page.close()
            
    except Exception as e:
        logger.error(f"Error scraping page {page_num}: {e}")
        return []


async def get_total_pages(page):
    """
    Get the total number of pages available
    
    Args:
        page: The main page to check pagination
        
    Returns:
        int: Total number of pages
    """
    try:
        # Look for pagination links to find the highest page number
        pagination_links = page.locator('ul.pagination a.page-link')
        link_count = await pagination_links.count()
        
        max_page = 1
        for i in range(link_count):
            link = pagination_links.nth(i)
            href = await link.get_attribute('href')
            if href and '/page/' in href:
                # Extract page number from URL like "/for-sale/page/226/"
                page_match = re.search(r'/page/(\d+)/', href)
                if page_match:
                    page_num = int(page_match.group(1))
                    max_page = max(max_page, page_num)
        
        logger.info(f"Total pages found: {max_page}")
        return max_page
        
    except Exception as e:
        logger.warning(f"Could not determine total pages: {e}")
        return 1


async def scrape_maltaproperty():
    """
    Scrape Malta Property website with parallel pagination (3 pages at a time)
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)  # Set to True for production
        context = await browser.new_context()
        page = await context.new_page()
        
        try:
            # Open the URL to get total pages
            logger.info(f"Opening {MALTA_PROPERTY_URL}")
            await page.goto(MALTA_PROPERTY_URL, timeout=60000)
            await page.wait_for_load_state('domcontentloaded')
            await page.wait_for_timeout(2000)
            
            logger.info("Page loaded successfully")
            
            # Get total number of pages
            total_pages = await get_total_pages(page)
            
            # Process pages in batches of 3
            current_page = 1
            while current_page <= total_pages:
                # Determine which pages to scrape in this batch
                page_batch = []
                for i in range(3):
                    if current_page + i <= total_pages:
                        page_batch.append(current_page + i)
                
                logger.info(f"Processing pages: {page_batch}")
                
                # Scrape 3 pages simultaneously
                batch_listings = await scrape_three_pages(context, page_batch)
                
                # Save data
                if batch_listings:
                    save_to_csv(batch_listings, 'maltaproperty_listings.csv')
                    save_to_json(batch_listings, 'maltaproperty_listings.json')
                    logger.info(f"Saved {len(batch_listings)} listings from pages {page_batch}")
                
                current_page += 3
                
                # Small delay between batches
                if current_page <= total_pages:
                    await asyncio.sleep(2)
            
            logger.info(f"Scraping completed! Processed {total_pages} pages")
            
        except Exception as e:
            logger.error(f"Error during scraping: {e}", exc_info=True)
            raise
        finally:
            await context.close()
            await browser.close()


async def weekly_status_check(listing_urls) -> dict:
    """
    Check if listing URLs are still active by verifying title exists
    Supports both single URL (str) and multiple URLs (list) for batch processing
    Uses shared browser context for efficiency
    
    Args:
        listing_urls: Single URL string or list of URLs to check
        
    Returns:
        dict: Mapping of {url: status_code} where status_code is 200 if active, 404 if inactive
    """
    # Normalize input to list
    if isinstance(listing_urls, str):
        listing_urls = [listing_urls]
    
    results = {}
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        
        async def check_single_url(url: str) -> tuple:
            """Check a single URL and return (url, status_code)"""
            context = await browser.new_context()
            page = await context.new_page()
            
            try:
                # Navigate to the listing URL
                await page.goto(url, timeout=30000)
                await page.wait_for_load_state('domcontentloaded')
                await page.wait_for_timeout(1000)  # Short wait
                
                # Check if title exists
                title_h1 = page.locator('div.page-title-wrap div.page-title h1')
                title_count = await title_h1.count()
                
                if title_count > 0:
                    # Title exists, listing is active
                    title_text = await title_h1.inner_text()
                    if title_text and title_text.strip():
                        return (url, 200)
                    else:
                        # Title element exists but is empty
                        return (url, 404)
                else:
                    # Title element doesn't exist, listing is inactive
                    return (url, 404)
                    
            except Exception as e:
                # Any error means we can't verify the listing is active
                logger.warning(f"Error checking listing {url}: {e}")
                return (url, 404)
                
            finally:
                await context.close()
        
        # Check all URLs in parallel
        tasks = [check_single_url(url) for url in listing_urls]
        check_results = await asyncio.gather(*tasks)
        
        # Convert list of tuples to dictionary
        for url, status_code in check_results:
            results[url] = status_code
        
        await browser.close()
    
    return results

async def monthly_detail_refresh(listing_url: str) -> dict:
    """
    Scrape a single property listing for monthly detail refresh
    
    Args:
        listing_url: URL of the listing to refresh
        
    Returns:
        Property data dictionary or None if error
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)  # Use headless for refresh tasks
        context = await browser.new_context()
        page = await context.new_page()
        
        try:
            logger.info(f"Refreshing listing details: {listing_url}")
            
            await page.goto(listing_url, timeout=60000)
            await page.wait_for_load_state('domcontentloaded')
            await page.wait_for_timeout(2000)
            
            # Initialize property data
            property_data = {
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }
            
            # Extract title
            try:
                title_h1 = page.locator('div.page-title-wrap div.page-title h1')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Extract location, bedrooms, bathrooms, size from item-address
            try:
                address_div = page.locator('div.page-title div.item-address.mt-2')
                if await address_div.count() > 0:
                    spans = address_div.locator('span')
                    span_count = await spans.count()
                    
                    # 1st span - location
                    if span_count > 0:
                        property_data['location'] = (await spans.nth(0).inner_text()).strip()
                    
                    # 2nd-4th spans - check for bedrooms, bathrooms, size by looking at yellow-text content
                    for i in range(1, span_count):
                        span_element = spans.nth(i)
                        span_text = await span_element.inner_text()
                        # Get the span with yellow-text class inside this span
                        yellow_span = span_element.locator('span.yellow-text')
                        if await yellow_span.count() > 0:
                            yellow_text = (await yellow_span.inner_text()).strip()
                            logger.info(f"Found detail: {yellow_text}")
                            
                            # Check what type of data this is based on yellow-text content
                            if "Bedrooms" in span_text:
                                # Get the number from the yellow span
                                property_data['bedrooms'] = yellow_text
                            elif "Bathrooms" in span_text:
                                # Get the number from the yellow span
                                property_data['bathrooms'] = yellow_text
                            elif "M2" in span_text:
                                # Get the size from the yellow span
                                property_data['size'] = f"{yellow_text}sqm"
            except Exception as e:
                logger.warning(f"Could not extract address details: {e}")
            
            # Extract ref and price
            try:
                price_wrap = page.locator('div.property-title-price-wrap')
                if await price_wrap.count() > 0:
                    # Reference
                    ref_span = price_wrap.locator('span.yellow-text')
                    if await ref_span.count() > 0:
                        property_data['ref'] = (await ref_span.inner_text()).strip()
                    
                    # Price (first span.price but not d-block large_price)
                    price_spans = price_wrap.locator('span.price:not(.d-block.large_price)')
                    if await price_spans.count() > 0:
                        price_text = (await price_spans.first.inner_text()).strip()
                        
                        # Handle price ranges like "€255,000 - €280,000" by taking the first price
                        if ' - ' in price_text:
                            price_text = price_text.split(' - ')[0].strip()
                        
                        # Extract currency and price (e.g., "€1,900,000")
                        match = re.match(r'([€$£])([\d,]+)', price_text)
                        if match:
                            currency_symbol = match.group(1)
                            # Convert currency symbol to code
                            if currency_symbol == '€':
                                property_data['currency'] = 'EUR'
                            elif currency_symbol == '$':
                                property_data['currency'] = 'USD'
                            elif currency_symbol == '£':
                                property_data['currency'] = 'GBP'
                            else:
                                property_data['currency'] = currency_symbol
                            property_data['price'] = match.group(2).replace(',', '')
                        else:
                            property_data['currency'] = None
                            property_data['price'] = price_text
            except Exception as e:
                logger.warning(f"Could not extract price details: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Extract property type (first li.property-overview-item)
            try:
                overview_item = page.locator('li.property-overview-item').first
                if await overview_item.count() > 0:
                    property_data['property_type'] = (await overview_item.inner_text()).strip()
            except Exception as e:
                logger.warning(f"Could not extract property type: {e}")
                property_data['property_type'] = None
            
            # Extract property description (all p tags inside third div.block-content-wrap)
            try:
                block_wraps = page.locator('div.block-content-wrap')
                if await block_wraps.count() >= 3:
                    desc_p_elements = block_wraps.nth(2).locator('p')
                    p_count = await desc_p_elements.count()
                    if p_count > 0:
                        descriptions = []
                        for i in range(p_count):
                            p_text = await desc_p_elements.nth(i).inner_text()
                            if p_text and p_text.strip():
                                descriptions.append(p_text.strip())
                        property_data['property_description'] = '\n'.join(descriptions) if descriptions else None
                    else:
                        property_data['property_description'] = None
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract description: {e}")
                property_data['property_description'] = None
            
            # Extract contact number from WhatsApp link
            try:
                whatsapp_btn = page.locator('a.btn.btn-secondary-outlined.whatsapp.w-100')
                if await whatsapp_btn.count() > 0:
                    href = await whatsapp_btn.get_attribute('href')
                    if href:
                        # Extract phone number from URL (e.g., phone=+35699113221)
                        phone_match = re.search(r'phone=([+\d]+)', href)
                        if phone_match:
                            property_data['contact_num'] = phone_match.group(1)
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Extract image links
            try:
                image_links = []
                
                # Get href from <a> class "d-block relative"
                d_block_links = page.locator('a.d-block.relative')
                d_block_count = await d_block_links.count()
                for i in range(d_block_count):
                    href = await d_block_links.nth(i).get_attribute('href')
                    if href and not href.startswith('data:'):
                        # Make absolute URL if relative
                        if not href.startswith('http'):
                            href = f"https://maltaproperty.com{href}"
                        image_links.append(href)
                
                # Get href from <a> elements inside div.single-slider-wrapper
                slider_links = page.locator('div.single-slider-wrapper a')
                slider_count = await slider_links.count()
                for i in range(slider_count):
                    href = await slider_links.nth(i).get_attribute('href')
                    if href and not href.startswith('data:'):
                        # Make absolute URL if relative
                        if not href.startswith('http'):
                            href = f"https://maltaproperty.com{href}"
                        image_links.append(href)
                
                # Remove duplicates and store as JSONB-compatible format
                unique_images = list(set(image_links))
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            logger.info(f"Successfully refreshed listing: {property_data.get('title', 'N/A')}")
            
            return property_data
            
        except Exception as e:
            logger.error(f"Error refreshing listing {listing_url}: {e}")
            return None
            
        finally:
            await context.close()
            await browser.close()


if __name__ == "__main__":
    asyncio.run(scrape_maltaproperty())
