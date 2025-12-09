"""
RE/MAX Malta scraper using Playwright
# Need De-duplication logic in saving functions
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

from src.config import REMAX_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('remax_malta')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


async def scrape_single_listing(context, listing_url):
    """
    Scrape a single property listing from RE/MAX Malta
    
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
                'scraped_at': datetime.now().isoformat(),
                'currency': 'EUR'  # Currency is always EUR according to spec
            }
            
            # Title and location from h1 in main-description--title
            try:
                title_container = new_page.locator('div.main-description--title h1')
                if await title_container.count() > 0:
                    full_title = (await title_container.inner_text()).strip()
                    property_data['title'] = full_title
                    logger.info(f"Title: {full_title}")
                    
                    # Extract location (after "in")
                    if ' in ' in full_title:
                        parts = full_title.split(' in ', 1)
                        location = parts[1].strip()   # "Sliema"
                        property_data['location'] = location
                    else:
                        property_data['location'] = None
                else:
                    property_data['title'] = None
                    property_data['location'] = None
                    
                logger.info(f"Location: {property_data.get('location')}")
            except Exception as e:
                logger.warning(f"Could not extract title/location: {e}")
                property_data['title'] = None
                property_data['location'] = None
            
            # Property type from hidden input field
            try:
                property_type_input = new_page.locator('input[type="hidden"][name="property-type"]')
                if await property_type_input.count() > 0:
                    property_type_value = await property_type_input.get_attribute('value')
                    property_data['property_type'] = property_type_value.strip() if property_type_value else None
                    # logger.info(f"Property type: {property_data['property_type']}")
                else:
                    property_data['property_type'] = None
            except Exception as e:
                logger.warning(f"Could not extract property_type: {e}")
                property_data['property_type'] = None
            
            # Price from p inside price-with-exchange--price
            try:
                price_container = new_page.locator('div.price-with-exchange--price p')
                if await price_container.count() > 0:
                    price_text = (await price_container.inner_text()).strip()
                    # Clean price (remove currency symbols, commas)
                    price_clean = re.sub(r'[€$£,]', '', price_text).strip()
                    property_data['price'] = price_clean
                    # logger.info(f"Price: {property_data['price']}")
                else:
                    property_data['price'] = None
            except Exception as e:
                logger.warning(f"Could not extract price: {e}")
                property_data['price'] = None
            
            # Ref from span.leading-none in first main-description--location
            try:
                location_container = new_page.locator('div.main-description--location').first
                ref_span = location_container.locator('span.leading-none')
                if await ref_span.count() > 0:
                    ref_text = (await ref_span.inner_text()).strip()
                    # Extract just the ID part from "REF-ID: 240231092-48" -> "240231092-48"
                    if 'REF-ID:' in ref_text:
                        ref_clean = ref_text.replace('REF-ID:', '').strip()
                    else:
                        ref_clean = ref_text
                    
                    property_data['ref'] = ref_clean
                    property_data['external_id'] = ref_clean  # external_id is same as cleaned ref
                    # logger.info(f"Ref/External ID: {ref_clean}")
                else:
                    property_data['ref'] = None
                    property_data['external_id'] = None
            except Exception as e:
                logger.warning(f"Could not extract ref: {e}")
                property_data['ref'] = None
                property_data['external_id'] = None
            
            # Bedrooms and bathrooms from overview-stats div
            try:
                stats_container = new_page.locator('div.overview-stats p')
                stats_count = await stats_container.count()
                
                if stats_count >= 1:
                    # First p element is bedrooms
                    bedrooms_text = (await stats_container.nth(0).inner_text()).strip()
                    # Skip if it contains 'sqm' (it's size info, not bedroom count)
                    if 'sqm' in bedrooms_text.lower():
                        property_data['bedrooms'] = None
                        property_data['bathrooms'] = None
                    else:
                        # Extract number from "2 Beds" -> "2"
                        bedroom_match = re.search(r'(\d+)', bedrooms_text)
                        property_data['bedrooms'] = bedroom_match.group(1) if bedroom_match else None
                        
                        if stats_count >= 2:
                            # Second p element is bathrooms
                            bathrooms_text = (await stats_container.nth(1).inner_text()).strip()
                            # Skip if it contains 'sqm'
                            if 'sqm' in bathrooms_text.lower():
                                property_data['bathrooms'] = None
                            else:
                                # Extract number from "1 Baths" -> "1"
                                bathroom_match = re.search(r'(\d+)', bathrooms_text)
                                property_data['bathrooms'] = bathroom_match.group(1) if bathroom_match else None
                        else:
                            property_data['bathrooms'] = None
                else:
                    property_data['bedrooms'] = None
                    property_data['bathrooms'] = None
                
                # logger.info(f"Bedrooms: {property_data['bedrooms']}, Bathrooms: {property_data['bathrooms']}")
            except Exception as e:
                logger.warning(f"Could not extract bedrooms/bathrooms: {e}")
                property_data['bedrooms'] = None
                property_data['bathrooms'] = None
            
            # Plot size, internal area, external area from overview section
            try:
                overview_container = new_page.locator('div.main-description--overview.scroll-margin-top--header div.row div.col-md-4')
                overview_count = await overview_container.count()
                
                # Initialize area fields
                property_data['plot_size'] = None
                property_data['internal_area'] = None  
                property_data['external_area'] = None
                
                # Extract numerical values from col-md-4 elements
                area_texts = []
                for i in range(min(overview_count, 3)):  # Get up to 3 elements
                    try:
                        area_text = (await overview_container.nth(i).inner_text()).strip()
                        # Extract only numbers from text like "Plot Size/Total Area: 85 sqm" -> "85"
                        number_match = re.search(r'(\d+(?:\.\d+)?)', area_text)
                        area_number = number_match.group(1) if number_match else None
                        area_texts.append(area_number)
                    except Exception:
                        area_texts.append(None)
                
                # Map the numerical values to appropriate fields
                if len(area_texts) >= 1 and area_texts[0]:
                    property_data['plot_size'] = area_texts[0]
                if len(area_texts) >= 2 and area_texts[1]:
                    property_data['internal_area'] = area_texts[1]
                if len(area_texts) >= 3 and area_texts[2]:
                    property_data['external_area'] = area_texts[2]
                
                # logger.info(f"Plot size: {property_data['plot_size']}, Internal area: {property_data['internal_area']}, External area: {property_data['external_area']}")
            except Exception as e:
                logger.warning(f"Could not extract area information: {e}")
                property_data['plot_size'] = None
                property_data['internal_area'] = None
                property_data['external_area'] = None
            
            # Property description from main-description--description
            try:
                desc_container = new_page.locator('div.main-description--description div')
                if await desc_container.count() > 0:
                    property_data['property_description'] = (await desc_container.inner_text()).strip()
                    # logger.info(f"Description length: {len(property_data['property_description'])} characters")
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract property description: {e}")
                property_data['property_description'] = None
            
            # Image links from style attribute of div elements in carousel-cell carousel-cell--image
            try:
                image_links = []
                image_container = new_page.locator('div.carousel-cell.carousel-cell--image div')
                image_count = await image_container.count()
                # logger.info(f"Found {image_count} image elements")
                
                for i in range(image_count):
                    try:
                        style_attr = await image_container.nth(i).get_attribute('style')
                        if style_attr:
                            # Simple approach: find any URL that contains jade.uptech.mt
                            if 'jade.uptech.mt' in style_attr:
                                # Extract everything between quotes after jade.uptech.mt
                                # Look for the pattern: url(&quot;https://jade.uptech.mt...&quot;)
                                start_idx = style_attr.find('https://jade.uptech.mt')
                                if start_idx != -1:
                                    # Find the end of the URL (either &quot; or ")
                                    end_markers = ['&quot;', '"', ')']
                                    end_idx = len(style_attr)
                                    
                                    for marker in end_markers:
                                        marker_pos = style_attr.find(marker, start_idx)
                                        if marker_pos != -1 and marker_pos < end_idx:
                                            end_idx = marker_pos
                                    
                                    if end_idx > start_idx:
                                        image_url = style_attr[start_idx:end_idx]
                                        if image_url.startswith('https://jade.uptech.mt'):
                                            image_links.append(image_url)
                                            # logger.info(f"Extracted image URL: {image_url}")
                                            
                    except Exception as e:
                        logger.warning(f"Error extracting image {i}: {e}")
                
                # Remove duplicates and store as JSON (limit to 10 images)
                unique_images = list(set(image_links))[:10]  # Limit to 10 images
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
                # logger.info(f"Found {len(unique_images)} unique images (limited to 10)")
                
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            # Contact number from first <a> element inside div class "mt-20 pl-20"
            try:
                # First try to scroll to and click the div to reveal contact information
                contact_div = new_page.locator('button#form-view-phone-details')
                if await contact_div.count() > 0:
                    # Scroll to element first
                    # await contact_div.scroll_into_view_if_needed()
                    # await asyncio.sleep(0.5)
                    
                    # Force click even if not visible
                    await contact_div.click()
                    await asyncio.sleep(2)  # Wait for any dynamic content to load
                
                contact_container = new_page.locator('div.mt-20.pl-20 p a').nth(0)
                if await contact_container.count() > 0:
                    contact_text = (await contact_container.inner_text()).strip()
                    property_data['contact_num'] = contact_text if contact_text else None
                    logger.info(f"Contact number: {property_data['contact_num']}")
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
                base_url = REMAX_URL.split('&page=')[0].split('?page=')[0]
                page_url = f"{base_url}&page={page_num}"
                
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
                    
                    # Find all property cards
                    property_elements = page.locator('div.property-card--information')
                    property_count = await property_elements.count()
                    
                    if property_count == 0:
                        logger.warning(f"Worker {worker_id}: No properties found on page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    logger.info(f"Worker {worker_id}: Found {property_count} properties on page {page_num}")
                    
                    # Get all listing URLs
                    listing_urls = []
                    for i in range(property_count):
                        try:
                            link_element = property_elements.nth(i).locator('a[href]').first
                            if await link_element.count() > 0:
                                href = await link_element.get_attribute('href')
                                if href:
                                    full_url = urljoin('https://remax-malta.com/', href)
                                    listing_urls.append(full_url)
                        except Exception as e:
                            logger.warning(f"Worker {worker_id}: Could not get href: {e}")
                    
                    logger.info(f"Worker {worker_id}: Collected {len(listing_urls)} listing URLs from page {page_num}")
                    
                    if not listing_urls:
                        page_queue.task_done()
                        continue
                    
                    # Scrape all listings from this page in batches of 3
                    batch_size = 3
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
                            await asyncio.sleep(.5)
                    
                    logger.info(f"Worker {worker_id}: Completed page {page_num}")
                    page_queue.task_done()
                    
                    # Delay before processing next page
                    await asyncio.sleep(random.uniform(1, 3))
                    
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


async def scrape_remax_malta():
    """
    Scrape RE/MAX Malta properties using 3 parallel browser workers
    Each worker independently processes pages from a shared queue
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    async with async_playwright() as p:
        # Launch browser
        browser = await p.chromium.launch(
            headless=True,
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
                await page.goto(REMAX_URL, wait_until='domcontentloaded', timeout=60000)
                await page.wait_for_load_state('domcontentloaded')
                await asyncio.sleep(2)
                
                # Find pagination buttons
                pagination_buttons = page.locator('div.pagination--button')
                button_count = await pagination_buttons.count()
                
                # Get the second to last pagination button
                if button_count >= 2:
                    second_last_button = pagination_buttons.nth(button_count - 2)
                    p_element = second_last_button.locator('p')
                    if await p_element.count() > 0:
                        max_pages_text = await p_element.inner_text()
                        try:
                            max_pages = int(max_pages_text.strip())
                            logger.info(f"Detected max_pages: {max_pages}")
                        except ValueError:
                            logger.warning(f"Could not parse max_pages from '{max_pages_text}', defaulting to 50")
                            max_pages = 50
                    else:
                        logger.warning("No <p> element found in second-to-last pagination button, defaulting to 50")
                        max_pages = 50
                else:
                    logger.warning(f"Only {button_count} pagination buttons found, defaulting to 50")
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
            
            # Start with pages 1-20 (or all pages if max_pages < 20)
            initial_page_count = min(20, max_pages)
            initial_pages = list(range(1, initial_page_count + 1))
            for page_num in initial_pages:
                await page_queue.put(page_num)
            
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
            logger.error(f"Error during RE/MAX Malta scraping: {e}", exc_info=True)
            raise
        finally:
            await browser.close()


def save_to_csv(data, filename='remax_malta_listings.csv'):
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


def save_to_json(data, filename='remax_malta_listings.json'):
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
    csv_file = DATA_DIR / 'remax_malta_listings.csv'
    json_file = DATA_DIR / 'remax_malta_listings.json'
    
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
                
                # Property description from main-description--description
                try:
                    desc_container = page.locator('div.main-description--description div')
                    if await desc_container.count() > 0:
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
    asyncio.run(scrape_remax_malta())