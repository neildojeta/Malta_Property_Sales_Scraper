"""
Property Market Malta scraper using Playwright
# Need De-duplication logic in saving functions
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

from src.config import PROPERTY_MARKET_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('propertymarket_malta')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


async def scrape_single_listing(context, listing, location, property_type, idx, listing_count):
    """
    Scrape a single property listing
    
    Args:
        context: Browser context to open new tabs
        listing: The listing element from search results
        location: Location/district name
        property_type: Property type category
        idx: Index of the listing
        listing_count: Total number of listings
    
    Returns:
        Property data dictionary or None if error
    """
    try:
        logger.info(f"Processing listing {idx + 1}/{listing_count}")
        
        # Get the listing URL from <a> tag inside div.searchResultListingPrice
        price_link = listing.locator('div.searchResultListingPrice a')
        
        if await price_link.count() > 0:
            href = await price_link.get_attribute('href')
            # Remove #calculator if present
            listing_url = href.split('#')[0] if href else None
            if listing_url and not listing_url.startswith('http'):
                listing_url = f"https://www.propertymarket.com.mt{listing_url}"
        else:
            logger.warning(f"No price link found for listing {idx + 1}")
            return None
        
        if not listing_url:
            logger.warning(f"Could not get URL for listing {idx + 1}")
            return None
        
        logger.info(f"Listing URL: {listing_url}")
        
        # Open new tab with retry logic
        new_page = await context.new_page()
        
        try:
            # Retry logic for page navigation
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    await new_page.goto(listing_url, timeout=60000)
                    await new_page.wait_for_load_state('domcontentloaded')
                    # Wait a bit for dynamic content
                    await new_page.wait_for_timeout(2000)
                    break  # Success, exit retry loop
                except Exception as e:
                    if attempt < max_retries - 1:
                        logger.warning(f"Attempt {attempt + 1} failed for {listing_url}: {e}. Retrying...")
                        await asyncio.sleep(2 * (attempt + 1))  # Exponential backoff
                    else:
                        logger.error(f"All {max_retries} attempts failed for {listing_url}: {e}")
                        raise
            
            # Extract data
            property_data = {
                'location': location,
                'property_type': property_type,
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }

            # Extract external_id from listing_url
            try:
                # Strip the base URL to get the path part
                # e.g., https://www.propertymarket.com.mt/view/3-bedroom-apartment-for-sale-attard-4122532301899192314 -> 3-bedroom-apartment-for-sale-attard-4122532301899192314
                if 'propertymarket.com.mt/view/' in listing_url:
                    property_data['external_id'] = listing_url.split('propertymarket.com.mt/view/')[1].rstrip('/')
                else:
                    property_data['external_id'] = listing_url
                logger.info(f"External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract external_id: {e}")
                property_data['external_id'] = listing_url

            # Extract raw HTML
            # try:
            #     property_data['raw_html'] = await new_page.content()
            #     logger.info("Raw HTML extracted successfully")
            # except Exception as e:
            #     logger.warning(f"Could not extract raw HTML: {e}")
            #     property_data['raw_html'] = None
            
            # Title
            try:
                title_h1 = new_page.locator('div#myListingDetailsTitle h1')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Price
            try:
                price_div = new_page.locator('div#myListingDetailsPrice')
                if await price_div.count() > 0:
                    price_text = (await price_div.inner_text()).strip()
                    # Extract currency and price (e.g., "€ 450,000")
                    match = re.match(r'([€$£])\s*([\d,]+)', price_text)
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
                logger.warning(f"Could not extract price: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Contact number
            try:
                contact_link = new_page.locator('div.mySidebarContactPhone a')
                if await contact_link.count() > 0:
                    property_data['contact_num'] = (await contact_link.inner_text()).strip()
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Property description
            try:
                desc_div = new_page.locator('div.listingDetailsDescription')
                if await desc_div.count() > 0:
                    # Get full text
                    full_text = await desc_div.inner_text()
                    # Remove h3 title
                    h3 = desc_div.locator('h3')
                    if await h3.count() > 0:
                        h3_text = await h3.inner_text()
                        full_text = full_text.replace(h3_text, '', 1).strip()
                    # Remove footer section
                    footer = desc_div.locator('div.listingDetailsDescriptionFooter')
                    if await footer.count() > 0:
                        footer_text = await footer.inner_text()
                        full_text = full_text.replace(footer_text, '').strip()
                    property_data['property_description'] = full_text
            except Exception as e:
                logger.warning(f"Could not extract description: {e}")
                property_data['property_description'] = None
            
            # Footer details (Ref, Bedrooms, etc.)
            try:
                footer_spans = new_page.locator('div.listingDetailsDescriptionFooter span')
                span_count = await footer_spans.count()
                for i in range(span_count):
                    span_html = await footer_spans.nth(i).inner_html()
                    
                    # Extract key from <strong> tag
                    strong_match = re.search(r'<strong>(.*?):</strong>', span_html)
                    if strong_match:
                        key = strong_match.group(1).lower().strip().replace(' ', '_')
                        # Extract value (text after </strong> tag, excluding the strong content)
                        value = re.sub(r'<strong>.*?</strong>\s*', '', span_html).strip()
                        # Remove any HTML tags from value
                        value = re.sub(r'<[^>]+>', '', value).strip()
                        property_data[key] = value
            except Exception as e:
                logger.warning(f"Could not extract footer details: {e}")
            
            # Process size field - extract only numerical value
            try:
                if 'size' in property_data and property_data['size']:
                    size_text = property_data['size']
                    # Extract numbers from size text (e.g., "115sqm" -> "115")
                    size_match = re.search(r'(\d+)', size_text)
                    if size_match:
                        property_data['size'] = size_match.group(1)
                        logger.info(f"Size processed: {size_text} -> {property_data['size']}")
                    else:
                        logger.warning(f"No numerical value found in size: {size_text}")
                        property_data['size'] = None
            except Exception as e:
                logger.warning(f"Could not process size field: {e}")
            
            # Extract bedrooms - first try from title, then from footer details
            try:
                bedrooms = None
                # First try to extract from title
                if 'title' in property_data and property_data['title']:
                    title_lower = property_data['title'].lower()
                    if 'bedroom' in title_lower:
                        # Look for number before 'bedroom'
                        bedroom_match = re.search(r'(\d+)\s*bedroom', title_lower)
                        if bedroom_match:
                            bedrooms = bedroom_match.group(1)
                            logger.info(f"Bedrooms from title: {bedrooms}")
                
                # If not found in title, check footer details
                if bedrooms is None and 'bedrooms' in property_data:
                    bedrooms = property_data['bedrooms']
                    logger.info(f"Bedrooms from footer: {bedrooms}")
                
                property_data['bedrooms'] = bedrooms
            except Exception as e:
                logger.warning(f"Could not extract bedrooms: {e}")
                property_data['bedrooms'] = None
            
            # Image links
            try:
                image_elements = new_page.locator('div.fotorama__thumb.fotorama__loaded.fotorama__loaded--img img')
                image_count = await image_elements.count()
                if image_count == 0:
                    image_elements = new_page.locator('div.fotorama__stage__frame.fotorama__loaded.fotorama__loaded--img.fotorama__active img')
                    image_count = await image_elements.count()
                image_links = []
                for i in range(image_count):
                    src = await image_elements.nth(i).get_attribute('src')
                    if src:
                        image_links.append(src)
                # Remove duplicates and store as JSONB-compatible format
                unique_images = list(set(image_links))
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
            
            return property_data
            
        finally:
            # Close the listing page with error handling
            try:
                if not new_page.is_closed():
                    await new_page.close()
            except Exception as cleanup_error:
                logger.warning(f"Error closing page for listing {idx + 1}: {cleanup_error}")
            
    except Exception as e:
        logger.error(f"Error scraping listing {idx + 1}: {e}", exc_info=True)
        return None


async def scrape_listing_details(page, context, location, property_type):
    """
    Scrape individual property listing details in parallel batches
    
    Args:
        page: The main page with search results
        context: Browser context to open new tabs
        location: Location/district name
        property_type: Property type category
    
    Returns:
        List of property data dictionaries
    """
    properties_data = []
    
    # Get all listing divs (only with trailing space in class name)
    listings = page.locator('div.searchResultListing[class="searchResultListing "]')
    listing_count = await listings.count()
    
    if listing_count == 0:
        logger.warning(f"No listings found for {location} - {property_type}")
        return properties_data
    
    logger.info(f"Found {listing_count} listings for {location} - {property_type}")
    
    # Process in batches of 10
    batch_size = 10
    for batch_start in range(0, listing_count, batch_size):
        batch_end = min(batch_start + batch_size, listing_count)
        logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {listing_count}")
        
        # Create tasks for current batch
        tasks = []
        for idx in range(batch_start, batch_end):
            listing = listings.nth(idx)
            task = scrape_single_listing(context, listing, location, property_type, idx, listing_count)
            tasks.append(task)
        
        # Execute batch in parallel
        batch_results = await asyncio.gather(*tasks)
        
        # Add successful results to properties_data
        for result in batch_results:
            if result:
                properties_data.append(result)
        
        # Small delay between batches
        if batch_end < listing_count:
            await asyncio.sleep(2)
    
    return properties_data


def save_to_csv(data, filename='propertymarket_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    
    # Check if file exists
    file_exists = filepath.exists()
    
    # Define a standard column order
    # standard_columns = [
    #     'location', 'property_type', 'title', 'currency', 'price',
    #     'contact_num', 'property_description', 'ref', 'size', 'bathrooms',
    #     'bedrooms', 'listing_url', 'image_links', 'scraped_at'
    # ]
    standard_columns = [
        'listing_url', 'external_id', 'location', 'title', 'property_type', 'bedrooms', 'bathrooms',
        'size', 'currency', 'price', 'property_description', 'contact_num', 'ref',
        'image_links', 'scraped_at'
    ]
    
    # If file exists, read existing headers
    existing_headers = []
    if file_exists:
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            existing_headers = reader.fieldnames if reader.fieldnames else []
    
    # Collect all unique keys from current data
    current_keys = set()
    for item in data:
        current_keys.update(item.keys())
    
    # If file exists, use existing headers as base, otherwise use standard columns
    if existing_headers:
        fieldnames = existing_headers
    else:
        # Create fieldnames: only use standard columns that exist in current data
        fieldnames = []
        for col in standard_columns:
            if col in current_keys:
                fieldnames.append(col)
    
    # Write to CSV (no need to check for new columns since we only use standard ones)
    if file_exists:
        # Append mode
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


def save_to_json(data, filename='propertymarket_listings.json'):
    """Save property data to JSON file"""
    if not data:
        logger.warning("No data to save to JSON")
        return
    
    filepath = DATA_DIR / filename
    
    # Load existing data if file exists
    existing_data = []
    if filepath.exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
    
    # Append new data
    existing_data.extend(data)
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(existing_data, f, indent=2, ensure_ascii=False)
    
    logger.info(f"Saved {len(data)} records to {filepath} (total: {len(existing_data)})")


def clear_data_files():
    """Clear existing CSV and JSON files at the start of a new run"""
    csv_file = DATA_DIR / 'propertymarket_listings.csv'
    json_file = DATA_DIR / 'propertymarket_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")


async def scrape_location(browser, location_index, total_locations):
    """
    Scrape a single location in its own browser context
    
    Args:
        browser: The browser instance
        location_index: Index of the location to scrape
        total_locations: Total number of locations
    """
    # Create a new context with stability settings
    context = await browser.new_context(
        viewport={'width': 1920, 'height': 1080},
        user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    )
    page = await context.new_page()
    
    # Add error event listeners
    page.on('crash', lambda: logger.error(f"[Location {location_index + 1}] Page crashed"))
    page.on('pageerror', lambda error: logger.error(f"[Location {location_index + 1}] Page error: {error}"))
    
    try:
        # Navigate to main page with retry logic
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logger.info(f"[Location {location_index + 1}/{total_locations}] Opening {PROPERTY_MARKET_URL} (attempt {attempt + 1})")
                await page.goto(PROPERTY_MARKET_URL)
                break  # Success, exit retry loop
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"[Location {location_index + 1}] Attempt {attempt + 1} failed: {e}. Retrying...")
                    await asyncio.sleep(3 * (attempt + 1))  # Exponential backoff
                else:
                    logger.error(f"[Location {location_index + 1}] All {max_retries} attempts failed: {e}")
                    raise
        
        # Click dropdown
        logger.info(f"[Location {location_index + 1}] Clicking mydropdown...")
        await page.click('dl.mydropdown')
        await page.wait_for_timeout(500)
        
        # Get all checkboxes
        checkboxes = page.locator('dl.mydropdown div.mymutliSelect input[type="checkbox"]')
        
        # Get the location text from the checkbox
        checkbox_element = checkboxes.nth(location_index)
        location = await checkbox_element.get_attribute('value')
        if not location:
            parent_label = page.locator(f'dl.mydropdown div.mymutliSelect label:has(input[type="checkbox"]:nth-child({location_index + 1}))')
            location = await parent_label.inner_text() if await parent_label.count() > 0 else f"Location_{location_index + 1}"
        
        logger.info(f"[Location {location_index + 1}] Processing: {location}")
        
        # Click the checkbox
        await checkboxes.nth(location_index).click()
        await page.wait_for_timeout(300)
        
        # Get property type options
        select_element = page.locator('div.searchBarLeftSmall:not(.searchBarLeftSmall2) select[name="pc"]')
        options = await select_element.locator('option').all_inner_texts()
        option_count = len(options)
        logger.info(f"[Location {location_index + 1}] Found {option_count} property type options")
        
        # Loop through each property type option
        for j in range(1, option_count):
        # for j in range(1, 2):  # Limit to first option for testing
            property_type = options[j].strip()
            logger.info(f"[Location {location_index + 1}] Processing property type {j}/{option_count - 1}: {property_type}")
            
            # Select the property type option
            await select_element.select_option(index=j)
            await page.wait_for_timeout(300)
            
            # Click submit button
            await page.click('input[type="submit"][name="btnForSale"]')
            await page.wait_for_load_state('networkidle')
            
            logger.info(f"[Location {location_index + 1}] Page loaded - {location}, {property_type}")
            
            # Scrape listings with pagination
            page_number = 1
            while True:
                logger.info(f"[Location {location_index + 1}] Scraping page {page_number} for {location} - {property_type}")
                
                # Scrape individual listings on current page
                listings_data = await scrape_listing_details(page, context, location, property_type)
                
                # Save data
                if listings_data:
                    save_to_csv(listings_data)
                    save_to_json(listings_data)
                
                # Check for pagination
                paging_div = page.locator('div#myPaging')
                if await paging_div.count() > 0:
                    next_links = paging_div.locator('a:not([title])')
                    next_link_count = await next_links.count()
                    
                    found_next = False
                    for link_idx in range(next_link_count):
                    # for link_idx in range(1):  # Limit to first 2 links for testing
                        link = next_links.nth(link_idx)
                        link_text = await link.inner_text()
                        
                        if link_text.strip().isdigit() and int(link_text.strip()) == page_number + 1:
                            # Retry logic for pagination navigation
                            pagination_max_retries = 2
                            for pagination_attempt in range(pagination_max_retries):
                                try:
                                    logger.info(f"[Location {location_index + 1}] Clicking next page: {page_number + 1} (attempt {pagination_attempt + 1})")
                                    await link.click()
                                    await page.wait_for_load_state('networkidle')
                                    await page.wait_for_timeout(1000)
                                    page_number += 1
                                    found_next = True
                                    break  # Success, exit retry loop
                                except Exception as e:
                                    if pagination_attempt < pagination_max_retries - 1:
                                        logger.warning(f"[Location {location_index + 1}] Pagination attempt {pagination_attempt + 1} failed: {e}. Retrying...")
                                        await asyncio.sleep(2)
                                    else:
                                        logger.error(f"[Location {location_index + 1}] Pagination failed after {pagination_max_retries} attempts: {e}")
                                        found_next = False
                            break
                    
                    if not found_next:
                        logger.info(f"[Location {location_index + 1}] No more pages found")
                        break
                else:
                    logger.info(f"[Location {location_index + 1}] No pagination found")
                    break
        
        logger.info(f"[Location {location_index + 1}] Completed scraping {location}")
        
    except Exception as e:
        logger.error(f"[Location {location_index + 1}] Error during scraping: {e}", exc_info=True)
        # Don't re-raise to prevent stopping other locations
    finally:
        try:
            # Ensure all pages in context are closed
            for page in context.pages:
                if not page.is_closed():
                    await page.close()
            await context.close()
        except Exception as cleanup_error:
            logger.warning(f"[Location {location_index + 1}] Error during cleanup: {cleanup_error}")


async def scrape_propertymarket():
    """
    Scrape Property Market Malta by:
    1. Opening PROPERTY_MARKET_URL
    2. Clicking <dl> class 'mydropdown'
    3. Loop through process of:
       - Click checkbox inside div class 'mymutliSelect' inside <dl> class 'mydropdown'
       - Click div class 'searchBarLeftSmall' (not searchBarLeftSmall2)
       - Select the second option element
       - Click input type="submit" with name 'btnForSale'
    
    Locations are scraped with up to 3 concurrent locations. When one location finishes,
    it immediately starts the next available location without waiting for others.
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    async with async_playwright() as p:
        # Launch browser with stability options to prevent error -536870904
        browser = await p.chromium.launch(
            headless=True,  # Set to True for production
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox', 
                '--disable-dev-shm-usage',
                '--disable-accelerated-2d-canvas',
                '--no-first-run',
                '--no-zygote',
                '--disable-gpu',
                '--disable-features=TranslateUI',
                '--disable-background-timer-throttling',
                '--disable-backgrounding-occluded-windows',
                '--disable-renderer-backgrounding'
            ]
        )
        
        # Create a temporary page to get the number of locations
        temp_context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080}
        )
        temp_page = await temp_context.new_page()
        
        # Add error handling for temp page
        temp_page.on('crash', lambda: logger.error("Temp page crashed during location count"))
        
        try:
            logger.info(f"Opening {PROPERTY_MARKET_URL} to get location count")
            await temp_page.goto(PROPERTY_MARKET_URL)
            
            await temp_page.click('dl.mydropdown')
            await temp_page.wait_for_timeout(500)
            
            checkboxes = temp_page.locator('dl.mydropdown div.mymutliSelect input[type="checkbox"]')
            checkbox_count = await checkboxes.count()
            
            logger.info(f"Found {checkbox_count} checkboxes to process")
            
        finally:
            await temp_context.close()
        
        try:
            # Process locations with rolling window of 5 concurrent tasks
            max_concurrent = 5
            current_location = 0
            active_tasks = []
            
            # Start initial batch of up to 5 locations
            for i in range(min(max_concurrent, checkbox_count)):
                task = asyncio.create_task(scrape_location(browser, current_location, checkbox_count))
                active_tasks.append((task, current_location))
                logger.info(f"Started location {current_location + 1} of {checkbox_count}")
                current_location += 1
            
            # Process remaining locations as others complete
            while active_tasks:
                # Wait for at least one task to complete
                done, pending = await asyncio.wait(
                    [task for task, _ in active_tasks], 
                    return_when=asyncio.FIRST_COMPLETED
                )
                
                # Process completed tasks
                for completed_task in done:
                    # Find and remove the completed task
                    for i, (task, location_idx) in enumerate(active_tasks):
                        if task == completed_task:
                            try:
                                await completed_task  # Get the result (and any exceptions)
                                logger.info(f"Completed location {location_idx + 1} of {checkbox_count}")
                            except Exception as e:
                                logger.error(f"Error in location {location_idx + 1}: {e}")
                            
                            # Remove completed task
                            active_tasks.pop(i)
                            break
                    
                    # Start next location if available
                    if current_location < checkbox_count:
                        # Small delay and cleanup before starting next location
                        await asyncio.sleep(1)
                        new_task = asyncio.create_task(scrape_location(browser, current_location, checkbox_count))
                        active_tasks.append((new_task, current_location))
                        logger.info(f"Started location {current_location + 1} of {checkbox_count}")
                        current_location += 1
            
            logger.info("Scraping completed!")
            
        except Exception as e:
            logger.error(f"Error during scraping: {e}", exc_info=True)
            raise
        finally:
            await browser.close()


async def weekly_status_check(listing_urls) -> dict:
    """
    Check if listing URLs are still active by verifying title exists
    Can accept single URL (str) or list of URLs for parallel checking
    
    Args:
        listing_urls: Single URL string or list of URL strings to check
        
    Returns:
        dict: Mapping of URL to status code (200 if active, 404 if inactive)
              For single URL, returns {url: status_code}
    """
    # Handle single URL case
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
                # Navigate to the listing URL with retry logic
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        await page.goto(url, timeout=30000)
                        await page.wait_for_load_state('domcontentloaded')
                        await page.wait_for_timeout(1000)
                        break
                    except Exception as e:
                        if attempt < max_retries - 1:
                            logger.warning(f"Status check attempt {attempt + 1} failed for {url}: {e}. Retrying...")
                            await asyncio.sleep(2 * (attempt + 1))
                        else:
                            logger.error(f"Status check failed after {max_retries} attempts for {url}: {e}")
                            return (url, 404)
                
                # Check if title exists
                title_h1 = page.locator('div#myListingDetailsPrice')
                title_count = await title_h1.count()
                
                if title_count > 0:
                    title_text = await title_h1.inner_text()
                    if title_text and title_text.strip():
                        return (url, 200)
                    else:
                        return (url, 404)
                else:
                    return (url, 404)
                    
            except Exception as e:
                logger.error(f"Error checking {url}: {e}")
                return (url, 404)
            finally:
                await context.close()
        
        # Process all URLs in parallel
        tasks = [check_single_url(url) for url in listing_urls]
        check_results = await asyncio.gather(*tasks)
        
        # Convert list of tuples to dict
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
            
            # Navigate with retry logic
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    await page.goto(listing_url, timeout=60000)
                    await page.wait_for_load_state('domcontentloaded')
                    await page.wait_for_timeout(2000)
                    break  # Success, exit retry loop
                except Exception as e:
                    if attempt < max_retries - 1:
                        logger.warning(f"Monthly refresh attempt {attempt + 1} failed for {listing_url}: {e}. Retrying...")
                        await asyncio.sleep(3 * (attempt + 1))
                    else:
                        logger.error(f"Monthly refresh failed after {max_retries} attempts for {listing_url}: {e}")
                        return None
            
            # Initialize property data
            property_data = {
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }
            # Extract external_id from listing_url
            try:
                # Strip the base URL to get the path part
                # e.g., https://www.propertymarket.com.mt/view/3-bedroom-apartment-for-sale-attard-4122532301899192314 -> 3-bedroom-apartment-for-sale-attard-4122532301899192314
                if 'propertymarket.com.mt/view/' in listing_url:
                    property_data['external_id'] = listing_url.split('propertymarket.com.mt/view/')[1].rstrip('/')
                else:
                    property_data['external_id'] = listing_url
                logger.info(f"External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract external_id: {e}")
                property_data['external_id'] = listing_url
            
            # Title
            try:
                title_h1 = page.locator('div#myListingDetailsTitle h1')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Price
            try:
                price_div = page.locator('div#myListingDetailsPrice')
                if await price_div.count() > 0:
                    price_text = (await price_div.inner_text()).strip()
                    # Extract currency and price (e.g., "€ 450,000")
                    match = re.match(r'([€$£])\s*([\d,]+)', price_text)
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
                logger.warning(f"Could not extract price: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Contact number
            try:
                contact_link = page.locator('div.mySidebarContactPhone a')
                if await contact_link.count() > 0:
                    property_data['contact_num'] = (await contact_link.inner_text()).strip()
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Property description
            try:
                desc_div = page.locator('div.listingDetailsDescription')
                if await desc_div.count() > 0:
                    # Get full text
                    full_text = await desc_div.inner_text()
                    # Remove h3 title
                    h3 = desc_div.locator('h3')
                    if await h3.count() > 0:
                        h3_text = await h3.inner_text()
                        full_text = full_text.replace(h3_text, '', 1).strip()
                    # Remove footer section
                    footer = desc_div.locator('div.listingDetailsDescriptionFooter')
                    if await footer.count() > 0:
                        footer_text = await footer.inner_text()
                        full_text = full_text.replace(footer_text, '').strip()
                    property_data['property_description'] = full_text
            except Exception as e:
                logger.warning(f"Could not extract description: {e}")
                property_data['property_description'] = None
            
            # Footer details (Ref, Bedrooms, etc.)
            try:
                footer_spans = page.locator('div.listingDetailsDescriptionFooter span')
                span_count = await footer_spans.count()
                for i in range(span_count):
                    span_html = await footer_spans.nth(i).inner_html()
                    
                    # Extract key from <strong> tag
                    strong_match = re.search(r'<strong>(.*?):</strong>', span_html)
                    if strong_match:
                        key = strong_match.group(1).lower().strip().replace(' ', '_')
                        # Extract value (text after </strong> tag, excluding the strong content)
                        value = re.sub(r'<strong>.*?</strong>\s*', '', span_html).strip()
                        # Remove any HTML tags from value
                        value = re.sub(r'<[^>]+>', '', value).strip()
                        property_data[key] = value
            except Exception as e:
                logger.warning(f"Could not extract footer details: {e}")
            
            # Process size field - extract only numerical value
            try:
                if 'size' in property_data and property_data['size']:
                    size_text = property_data['size']
                    # Extract numbers from size text (e.g., "115sqm" -> "115")
                    size_match = re.search(r'(\d+)', size_text)
                    if size_match:
                        property_data['size'] = size_match.group(1)
                        logger.info(f"Size processed: {size_text} -> {property_data['size']}")
                    else:
                        logger.warning(f"No numerical value found in size: {size_text}")
                        property_data['size'] = None
            except Exception as e:
                logger.warning(f"Could not process size field: {e}")
            
            # Extract bedrooms - first try from title, then from footer details  
            try:
                bedrooms = None
                # First try to extract from title
                if 'title' in property_data and property_data['title']:
                    title_lower = property_data['title'].lower()
                    if 'bedroom' in title_lower:
                        # Look for number before 'bedroom'
                        bedroom_match = re.search(r'(\d+)\s*bedroom', title_lower)
                        if bedroom_match:
                            bedrooms = bedroom_match.group(1)
                            logger.info(f"Bedrooms from title: {bedrooms}")
                
                # If not found in title, check footer details
                if bedrooms is None and 'bedrooms' in property_data:
                    bedrooms = property_data['bedrooms']
                    logger.info(f"Bedrooms from footer: {bedrooms}")
                
                property_data['bedrooms'] = bedrooms
            except Exception as e:
                logger.warning(f"Could not extract bedrooms: {e}")
                property_data['bedrooms'] = None
            
            # Image links
            try:
                image_elements = page.locator('div.fotorama__thumb.fotorama__loaded.fotorama__loaded--img img')
                image_count = await image_elements.count()
                if image_count == 0:
                    image_elements = page.locator('div.fotorama__stage__frame.fotorama__loaded.fotorama__loaded--img.fotorama__active img')
                    image_count = await image_elements.count()
                image_links = []
                for i in range(image_count):
                    src = await image_elements.nth(i).get_attribute('src')
                    if src:
                        image_links.append(src)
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
    asyncio.run(scrape_propertymarket())
