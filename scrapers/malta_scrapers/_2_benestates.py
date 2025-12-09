"""
Ben Estates Malta scraper using Playwright
# Create 3 worker tasks
# No need for duplicate checker (accurate records)
# Still don't have monthly checker and weekly status check functions
"""
import sys
import asyncio
import csv
import json
import re
import random
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import BENESTATES_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('benestates')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


async def scrape_single_listing(context, listing_url):
    """
    Scrape a single property listing from Ben Estates Malta
    
    Args:
        context: Browser context to open new tabs
        listing_url: URL of the listing to scrape
    
    Returns:
        Property data dictionary or None if error
    """
    try:
        logger.info(f"Processing listing: {listing_url}")
        
        # Open new tab with retry logic
        new_page = await context.new_page()
        await new_page.wait_for_load_state('domcontentloaded')
        delay = random.uniform(2, 5)
        await asyncio.sleep(delay)
        
        try:
            # Retry logic for page navigation
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    # Add random delay between requests
                    if attempt > 0:
                        # delay = random.uniform(2, 5)
                        await asyncio.sleep(delay)
                    
                    response = await new_page.goto(listing_url, timeout=60000)
                    await new_page.wait_for_load_state('domcontentloaded')
                    await new_page.wait_for_timeout(1000)  # Short wait
                    
                    # Check for error responses
                    if response and response.status >= 400:
                        logger.warning(f"HTTP {response.status} for {listing_url} (attempt {attempt + 1})")
                        if attempt < max_retries - 1:
                            continue
                        else:
                            logger.error(f"Persistent HTTP error {response.status} for {listing_url}")
                            return None
                    
                    await new_page.wait_for_load_state('domcontentloaded')
                    # Random wait to appear more human-like
                    await new_page.wait_for_timeout(random.randint(1500, 3000))
                    break  # Success, exit retry loop
                    
                except Exception as e:
                    if attempt < max_retries - 1:
                        logger.warning(f"Attempt {attempt + 1} failed for {listing_url}: {e}. Retrying...")
                        await asyncio.sleep(2 * (attempt + 1))  # Exponential backoff
                    else:
                        logger.error(f"All {max_retries} attempts failed for {listing_url}: {e}")
                        raise
            
            # Initialize property data
            property_data = {
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }
            
            # Extract external_id from listing_url
            try:
                if 'benestates.com/property/' in listing_url:
                    external_id = listing_url.split('benestates.com/property/')[1].rstrip('/')
                    if not external_id.endswith('/'):
                        external_id += '/'
                    property_data['external_id'] = external_id
                else:
                    property_data['external_id'] = listing_url
                logger.info(f"External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract external_id: {e}")
                property_data['external_id'] = listing_url
            
            # Location from p.eap-inner-property-locality
            try:
                location_p = new_page.locator('p.eap-inner-property-locality')
                if await location_p.count() > 0:
                    property_data['location'] = (await location_p.inner_text()).strip()
                    logger.info(f"Location: {property_data['location']}")
                else:
                    property_data['location'] = None
            except Exception as e:
                logger.warning(f"Could not extract location: {e}")
                property_data['location'] = None
            
            # Title and property_type from h1.eap-inner-property-title
            try:
                title_h1 = new_page.locator('h1.eap-inner-property-title')
                if await title_h1.count() > 0:
                    full_title = (await title_h1.inner_text()).strip()
                    property_data['title'] = full_title
                    property_data['property_type'] = full_title  # Same value for both
                    logger.info(f"Title/Property Type: {full_title}")
                else:
                    property_data['title'] = None
                    property_data['property_type'] = None
            except Exception as e:
                logger.warning(f"Could not extract title/property_type: {e}")
                property_data['title'] = None
                property_data['property_type'] = None
            
            # Currency and price from h2.eap-inner-property-price
            try:
                price_h2 = new_page.locator('h2.eap-inner-property-price')
                if await price_h2.count() > 0:
                    price_text = (await price_h2.inner_text()).strip()  # e.g., "€ 269"
                    
                    # Extract currency
                    if '€' in price_text:
                        property_data['currency'] = 'EUR'
                    elif '$' in price_text:
                        property_data['currency'] = 'USD'
                    elif '£' in price_text:
                        property_data['currency'] = 'GBP'
                    else:
                        property_data['currency'] = None
                    
                    # Extract price (remove currency symbols, commas, spaces)
                    price_clean = re.sub(r'[€$£,\s]', '', price_text).strip()
                    property_data['price'] = price_clean if price_clean else None
                    
                    logger.info(f"Currency: {property_data['currency']}, Price: {property_data['price']}")
                else:
                    property_data['currency'] = None
                    property_data['price'] = None
            except Exception as e:
                logger.warning(f"Could not extract currency/price: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Ref from span.eap-inner-property-ref
            try:
                ref_span = new_page.locator('span.eap-inner-property-ref')
                if await ref_span.count() > 0:
                    property_data['ref'] = (await ref_span.inner_text()).strip()
                    logger.info(f"Ref: {property_data['ref']}")
                else:
                    property_data['ref'] = None
            except Exception as e:
                logger.warning(f"Could not extract ref: {e}")
                property_data['ref'] = None
            
            # Bedrooms from strong.eap-inner-property-bedrooms
            try:
                bedrooms_strong = new_page.locator('strong.eap-inner-property-bedrooms')
                if await bedrooms_strong.count() > 0:
                    property_data['bedrooms'] = (await bedrooms_strong.inner_text()).strip()
                else:
                    property_data['bedrooms'] = None
            except Exception as e:
                logger.warning(f"Could not extract bedrooms: {e}")
                property_data['bedrooms'] = None
            
            # Bathrooms from strong.eap-inner-property-bathrooms
            try:
                bathrooms_strong = new_page.locator('strong.eap-inner-property-bathrooms')
                if await bathrooms_strong.count() > 0:
                    property_data['bathrooms'] = (await bathrooms_strong.inner_text()).strip()
                else:
                    property_data['bathrooms'] = None
            except Exception as e:
                logger.warning(f"Could not extract bathrooms: {e}")
                property_data['bathrooms'] = None
            
            logger.info(f"Bedrooms: {property_data['bedrooms']}, Bathrooms: {property_data['bathrooms']}")
            
            # Plot size from strong.eap-inner-property-area
            try:
                plot_size_strong = new_page.locator('strong.eap-inner-property-area')
                if await plot_size_strong.count() > 0:
                    plot_size_text = (await plot_size_strong.inner_text()).strip()
                    # Extract only numerical value (e.g., "120 sqm" -> "120")
                    plot_match = re.search(r'(\d+(?:\.\d+)?)', plot_size_text)
                    property_data['plot_size'] = plot_match.group(1) if plot_match else None
                else:
                    property_data['plot_size'] = None
            except Exception as e:
                logger.warning(f"Could not extract plot_size: {e}")
                property_data['plot_size'] = None
            
            # Internal area from strong.eap-inner-property-inside-area
            try:
                internal_area_strong = new_page.locator('strong.eap-inner-property-inside-area')
                if await internal_area_strong.count() > 0:
                    internal_area_text = (await internal_area_strong.inner_text()).strip()
                    # Extract only numerical value (e.g., "95 sqm" -> "95")
                    internal_match = re.search(r'(\d+(?:\.\d+)?)', internal_area_text)
                    property_data['internal_area'] = internal_match.group(1) if internal_match else None
                else:
                    property_data['internal_area'] = None
            except Exception as e:
                logger.warning(f"Could not extract internal_area: {e}")
                property_data['internal_area'] = None
            
            # External area from strong.eap-inner-property-outside-area
            try:
                external_area_strong = new_page.locator('strong.eap-inner-property-outside-area')
                if await external_area_strong.count() > 0:
                    external_area_text = (await external_area_strong.inner_text()).strip()
                    # Extract only numerical value (e.g., "25 sqm" -> "25")
                    external_match = re.search(r'(\d+(?:\.\d+)?)', external_area_text)
                    property_data['external_area'] = external_match.group(1) if external_match else None
                else:
                    property_data['external_area'] = None
            except Exception as e:
                logger.warning(f"Could not extract external_area: {e}")
                property_data['external_area'] = None
            
            logger.info(f"Plot size: {property_data['plot_size']}, Internal area: {property_data['internal_area']}, External area: {property_data['external_area']}")
            
            # Property description from div.eap-inner-property-description-field
            try:
                desc_div = new_page.locator('div.eap-inner-property-description-field')
                if await desc_div.count() > 0:
                    property_data['property_description'] = (await desc_div.inner_text()).strip()
                    logger.info(f"Description length: {len(property_data['property_description'])} characters")
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract property description: {e}")
                property_data['property_description'] = None
            
            # Image links from img src inside div.photo-holder
            try:
                image_links = []
                photo_holders = new_page.locator('div.photo-holder img')
                image_count = await photo_holders.count()
                logger.info(f"Found {image_count} image elements")
                
                for i in range(min(image_count, 5)):  # Limit to 5 images
                    try:
                        src = await photo_holders.nth(i).get_attribute('src')
                        if src and src.startswith('http'):
                            image_links.append(src)
                    except Exception as e:
                        logger.warning(f"Error extracting image {i}: {e}")
                
                # Remove duplicates and store as JSON
                unique_images = list(set(image_links))
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
                logger.info(f"Found {len(unique_images)} unique images")
                
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            # Contact number from a.agent-whatsapp href
            try:
                whatsapp_link = new_page.locator('a.agent-whatsapp')
                if await whatsapp_link.count() > 0:
                    href = await whatsapp_link.get_attribute('href')
                    if href and 'wa.me/' in href:
                        # Extract phone from "https://wa.me/+35679268313" -> "+35679268313"
                        contact_num = href.split('wa.me/')[1]
                        property_data['contact_num'] = contact_num
                        logger.info(f"Contact number: {property_data['contact_num']}")
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
            return property_data
            
        finally:
            # Close the listing page with error handling
            try:
                if not new_page.is_closed():
                    await new_page.close()
            except Exception as cleanup_error:
                logger.warning(f"Error closing page for listing: {cleanup_error}")
            
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


async def scrape_page_worker(browser, worker_id, page_queue, all_properties_data):
    """
    Worker function that processes pages from a shared queue
    Each worker has its own browser context
    
    Args:
        browser: Playwright browser instance
        worker_id: Unique identifier for this worker
        page_queue: asyncio.Queue containing page numbers to process
        all_properties_data: Shared list to store results
    """
    # Random viewport and user agent for this worker
    viewports = [
        {'width': 1920, 'height': 1080},
        {'width': 1366, 'height': 768},
        {'width': 1440, 'height': 900},
        {'width': 1536, 'height': 864}
    ]
    
    user_agents = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    ]
    
    context = await browser.new_context(
        viewport=random.choice(viewports),
        user_agent=random.choice(user_agents)
    )
    
    try:
        while True:
            try:
                # Get next page number from queue (timeout after 10 seconds if queue is empty)
                page_num = await asyncio.wait_for(page_queue.get(), timeout=10.0)
                if page_num is None:  # Shutdown signal
                    break
                
                logger.info(f"Worker {worker_id}: Processing page {page_num}")
                
                # Build page URL
                base_url = BENESTATES_URL.split('&current_page=')[0].split('?current_page=')[0]
                page_url = f"{base_url}&current_page={page_num}"
                
                # Create new page for this URL
                page = await context.new_page()
                
                try:
                    # Navigate to page
                    response = await page.goto(page_url, wait_until='domcontentloaded', timeout=60000)
                    
                    if response and response.status >= 400:
                        logger.warning(f"Worker {worker_id}: HTTP {response.status} for page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    await page.wait_for_load_state('domcontentloaded')
                    await asyncio.sleep(random.uniform(2, 4))
                    
                    # Find all property links with class redirect-inner eap-property-url
                    property_links = page.locator('a.redirect-inner.eap-property-url')
                    await property_links.first.wait_for(state='visible', timeout=10000)
                    property_count = await property_links.count()
                    
                    if property_count == 0:
                        logger.warning(f"Worker {worker_id}: No properties found on page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    logger.info(f"Worker {worker_id}: Found {property_count} properties on page {page_num}")
                    
                    # Get all listing URLs
                    listing_urls = []
                    for i in range(property_count):
                        try:
                            href = await property_links.nth(i).get_attribute('href')
                            if href:
                                # Ensure full URL
                                if not href.startswith('http'):
                                    full_url = urljoin('https://benestates.com/', href)
                                else:
                                    full_url = href
                                listing_urls.append(full_url)
                        except Exception as e:
                            logger.warning(f"Worker {worker_id}: Could not get href: {e}")
                    
                    logger.info(f"Worker {worker_id}: Collected {len(listing_urls)} listing URLs from page {page_num}")
                    
                    if not listing_urls:
                        page_queue.task_done()
                        continue
                    
                    # Scrape all listings from this page in batches of 3
                    batch_size = 5
                    for batch_start in range(0, len(listing_urls), batch_size):
                        batch_end = min(batch_start + batch_size, len(listing_urls))
                        batch_urls = listing_urls[batch_start:batch_end]
                        
                        logger.info(f"Worker {worker_id}: Processing batch {batch_start+1}-{batch_end} of {len(listing_urls)} listings on page {page_num}")
                        
                        # Create tasks for current batch
                        tasks = [scrape_single_listing(context, url) for url in batch_urls]
                        
                        # Execute batch in parallel
                        batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                        
                        # Process results
                        for result in batch_results:
                            if isinstance(result, dict):
                                all_properties_data.append(result)
                                save_to_csv([result])
                                save_to_json([result])
                            elif isinstance(result, Exception):
                                logger.error(f"Worker {worker_id}: Listing failed with exception: {result}")
                        
                        # Small delay between batches
                        if batch_end < len(listing_urls):
                            await asyncio.sleep(1)
                    
                    logger.info(f"Worker {worker_id}: Completed page {page_num}")
                    page_queue.task_done()
                    
                    # Delay before processing next page
                    await asyncio.sleep(random.uniform(2, 4))
                    
                except Exception as e:
                    logger.error(f"Worker {worker_id}: Error processing page {page_num}: {e}")
                    page_queue.task_done()
                    
                finally:
                    if not page.is_closed():
                        await page.close()
                        
            except asyncio.TimeoutError:
                # No more pages in queue, worker can exit
                logger.info(f"Worker {worker_id}: No more pages to process, shutting down")
                break
            except Exception as e:
                logger.error(f"Worker {worker_id}: Error in worker loop: {e}")
                continue
                
    finally:
        await context.close()
        logger.info(f"Worker {worker_id}: Context closed")


async def scrape_benestates():
    """
    Scrape Ben Estates Malta properties using 3 parallel browser workers
    Each worker independently processes pages from a shared queue
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    async with async_playwright() as p:
        # Launch browser
        browser = await p.chromium.launch(
            headless=False,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu'
            ]
        )
        
        try:
            # First, fetch the first page to determine max_pages
            logger.info("Fetching first page to determine total number of pages...")
            context = await browser.new_context()
            page = await context.new_page()
            
            try:
                await page.goto(BENESTATES_URL, wait_until='domcontentloaded', timeout=60000)
                await page.wait_for_load_state('domcontentloaded')
                await asyncio.sleep(2)
                
                # Wait for pagination to be visible
                await page.wait_for_selector('div.eap-paginator ul.list-inline', state='visible', timeout=10000)
                
                # Find pagination - look for li elements with <a> tags (excluding arrow buttons)
                buttons_div = page.locator('div.eap-paginator ul.list-inline')
                # Get all <li> elements that contain <a> tags with numeric text
                pagination_links = buttons_div.locator('li:has(a)')
                link_count = await pagination_links.count()
                
                # The second to last <li> with an <a> tag should contain the max page number
                # (last one is the arrow button with class paginator-arrow)
                if link_count >= 2:
                    # Iterate backwards to find the last numeric page link (before the arrow)
                    max_pages = 50  # default
                    for i in range(link_count - 1, -1, -1):
                        try:
                            li_element = pagination_links.nth(i)
                            # Check if this is the arrow button (skip it)
                            class_attr = await li_element.get_attribute('class')
                            if class_attr and 'paginator-arrow' in class_attr:
                                continue
                            
                            # Get the <a> tag's text
                            a_element = li_element.locator('a')
                            if await a_element.count() > 0:
                                page_text = (await a_element.inner_text()).strip()
                                if page_text.isdigit():
                                    max_pages = int(page_text)
                                    logger.info(f"Detected max_pages: {max_pages}")
                                    break
                        except Exception as e:
                            logger.warning(f"Error parsing pagination link {i}: {e}")
                            continue
                    
                    if max_pages == 50:
                        logger.warning("Could not detect max_pages from pagination, defaulting to 50")
                else:
                    logger.warning(f"Only {link_count} pagination links found, defaulting to 50")
                    max_pages = 50
            except Exception as e:
                logger.warning(f"Error detecting max_pages: {e}, defaulting to 50")
                max_pages = 50
            finally:
                await page.close()
                await context.close()
            
            # Shared data structures
            all_properties_data = []
            page_queue = asyncio.Queue()
            
            # Extract starting page from BENESTATES_URL
            start_page = 1
            if 'current_page=' in BENESTATES_URL:
                try:
                    start_page_str = BENESTATES_URL.split('current_page=')[1].split('&')[0]
                    start_page = int(start_page_str)
                    logger.info(f"Starting from page {start_page} (from URL)")
                except (ValueError, IndexError):
                    logger.warning(f"Could not parse start page from URL, starting from page 1")
                    start_page = 1
            
            # Start with pages from start_page to start_page+19 (or max_pages)
            initial_page_count = min(start_page + 19, max_pages)
            initial_pages = list(range(start_page, initial_page_count + 1))
            for page_num in initial_pages:
                await page_queue.put(page_num)
            
            logger.info(f"Queued pages {start_page} to {initial_page_count} for initial processing")
            
            # Create 3 worker tasks
            num_workers = 3
            workers = []
            
            for worker_id in range(num_workers):
                worker = asyncio.create_task(
                    scrape_page_worker(browser, worker_id + 1, page_queue, all_properties_data)
                )
                workers.append(worker)
            
            logger.info(f"Started {num_workers} browser workers to process pages in parallel (max_pages: {max_pages})")
            
            # Monitor workers and add more pages if needed
            page_counter = initial_page_count
            monitoring_active = True
            
            while monitoring_active:
                # Check queue size and active workers
                queue_size = page_queue.qsize()
                active_workers = sum(1 for w in workers if not w.done())
                
                if queue_size < 5 and active_workers > 0 and page_counter < max_pages:
                    # Add more pages (smaller batches)
                    for _ in range(5):
                        page_counter += 1
                        if page_counter <= max_pages:
                            await page_queue.put(page_counter)
                    logger.info(f"Added pages up to {page_counter} to queue")
                
                # Check if all workers are done
                if active_workers == 0:
                    monitoring_active = False
                    break
                
                # Wait before next check
                await asyncio.sleep(10)
                
                # Log progress
                if len(all_properties_data) > 0:
                    logger.info(f"Progress: {len(all_properties_data)} properties scraped, {active_workers} workers active, {queue_size} pages in queue")
            
            # Signal workers to shutdown
            for _ in range(num_workers):
                await page_queue.put(None)
            
            # Wait for all workers to complete
            await asyncio.gather(*workers, return_exceptions=True)
            
            logger.info(f"Scraping completed! Total properties scraped: {len(all_properties_data)}")
            
        except Exception as e:
            logger.error(f"Error during Ben Estates Malta scraping: {e}", exc_info=True)
            raise
        finally:
            await browser.close()


def save_to_csv(data, filename='benestates_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    
    # Check if file exists
    file_exists = filepath.exists()
    
    # Define standard column order
    standard_columns = [
        'listing_url', 'external_id', 'location', 'title', 'property_type', 'bedrooms', 'bathrooms',
        'price', 'currency', 'plot_size', 'internal_area', 'external_area', 'property_description', 'ref',
        'contact_num', 'image_links', 'scraped_at'
    ]
    # standard_columns = [
    #     'listing_url', 'external_id', 'location', 'title', 'property_type', 'bedrooms', 'bathrooms',
    #     'price', 'currency', 'plot_size', 'internal_area', 'external_area', 'property_description', 'ref',
    #     'image_links', 'scraped_at'
    # ]
    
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
    
    # Write to CSV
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


def save_to_json(data, filename='benestates_listings.json'):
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
    csv_file = DATA_DIR / 'benestates_listings.csv'
    json_file = DATA_DIR / 'benestates_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")

async def weekly_status_check(listing_urls) -> dict:
    """
    Check if listing URLs are still active by verifying description exists
    Accepts single URL (str) or list of URLs for batch processing with shared browser context
    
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
        context = await browser.new_context()
        
        async def check_single_url(url: str) -> tuple:
            """Check a single URL and return (url, status_code)"""
            page = await context.new_page()
            
            try:
                # Navigate to the listing URL
                await page.goto(url, timeout=30000)
                await page.wait_for_load_state('domcontentloaded')
                await page.wait_for_timeout(1000)  # Short wait
                
                # Property description from div.eap-inner-property-description-field
                try:
                    desc_div = page.locator('div.eap-inner-property-description-field')
                    if await desc_div.count() > 0:
                        return (url, 200)
                    else:
                        return (url, 404)
                except Exception as e:
                    logger.warning(f"Could not extract property description: {e}")
                    return (url, 404)
                    
            except Exception as e:
                # Any error means we can't verify the listing is active
                logger.warning(f"Error checking listing {url}: {e}")
                return (url, 404)
                
            finally:
                await page.close()
        
        # Check all URLs in parallel
        check_tasks = [check_single_url(url) for url in listing_urls]
        check_results = await asyncio.gather(*check_tasks)
        
        # Build results dict
        for url, status_code in check_results:
            results[url] = status_code
        
        await context.close()
        await browser.close()
    
    return results

if __name__ == "__main__":
    asyncio.run(scrape_benestates())