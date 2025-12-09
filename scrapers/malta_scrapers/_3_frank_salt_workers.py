"""
Frank Salt Malta scraper using Playwright with 3 worker browsers
# Needs De-duplication 
"""
import sys
import asyncio
import csv
import json
import re
import random
from pathlib import Path
from datetime import datetime

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import FRANK_SALT_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('frank_salt_workers')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


async def scrape_single_listing(context, listing_url):
    """
    Scrape a single property listing from Frank Salt
    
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
        
        try:
            # Retry logic for page navigation with 403 handling
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    # Add random delay between requests
                    if attempt > 0:
                        delay = random.uniform(2, 5)
                        await asyncio.sleep(delay)
                    
                    response = await new_page.goto(listing_url, timeout=60000)
                    
                    # Check for 403 response
                    if response and response.status == 403:
                        logger.warning(f"403 Forbidden for {listing_url} (attempt {attempt + 1})")
                        if attempt < max_retries - 1:
                            continue
                        else:
                            logger.error(f"Persistent 403 for {listing_url} after {max_retries} attempts")
                            return None
                    
                    await new_page.wait_for_load_state('domcontentloaded')
                    # Random wait to appear more human-like
                    await new_page.wait_for_timeout(random.randint(1500, 3000))
                    break  # Success, exit retry loop
                    
                except Exception as e:
                    if "403" in str(e) or "Forbidden" in str(e):
                        logger.warning(f"403 error for {listing_url} (attempt {attempt + 1}): {e}")
                        if attempt < max_retries - 1:
                            await asyncio.sleep(random.uniform(3, 7))
                            continue
                        else:
                            logger.error(f"Persistent 403 for {listing_url}: {e}")
                            return None
                    elif attempt < max_retries - 1:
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
                # Convert https://franksalt.com.mt/property/032506/ -> property/032506/
                if 'franksalt.com.mt/' in listing_url:
                    external_id = listing_url.split('franksalt.com.mt/')[1].rstrip('/')
                    if not external_id.endswith('/'):
                        external_id += '/'
                    property_data['external_id'] = external_id
                else:
                    property_data['external_id'] = listing_url
                logger.info(f"External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract external_id: {e}")
                property_data['external_id'] = listing_url
            
            # Title
            try:
                title_h1 = new_page.locator('h1.elementor-heading-title.elementor-size-default')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
                else:
                    property_data['title'] = None
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Property type and location from first h2
            try:
                h2_elements = new_page.locator('h2.elementor-heading-title.elementor-size-default')
                h2_count = await h2_elements.count()
                
                property_type_found = False
                location_found = False
                
                if h2_count > 0:
                    h2_element = h2_elements.nth(0)
                    h2_text = (await h2_element.inner_text()).strip()
                    
                    # Parse "Apartment in The Shoreline at Smart City"
                    if ' in ' in h2_text:
                        parts = h2_text.split(' in ', 1)
                        property_data['property_type'] = parts[0].strip()
                        property_data['location'] = parts[1].strip()
                        property_type_found = True
                        location_found = True
                    else:
                        property_data['property_type'] = h2_text
                        property_type_found = True
                        property_data['location'] = None
                
                if not property_type_found:
                    property_data['property_type'] = None
                if not location_found:
                    property_data['location'] = None
                    
            except Exception as e:
                logger.warning(f"Could not extract property type and location: {e}")
                property_data['property_type'] = None
                property_data['location'] = None
            
            # Currency and price
            try:
                currency_symbols = new_page.locator('span.currency-symbol-container')
                price_containers = new_page.locator('span.currency-price-container')
                
                if await currency_symbols.count() > 0:
                    currency_symbol = currency_symbols.nth(0)
                    currency_text = (await currency_symbol.inner_text()).strip()
                    # Convert symbol to code
                    if currency_text == '€':
                        property_data['currency'] = 'EUR'
                    elif currency_text == '$':
                        property_data['currency'] = 'USD'
                    elif currency_text == '£':
                        property_data['currency'] = 'GBP'
                    else:
                        property_data['currency'] = currency_text
                else:
                    property_data['currency'] = None
                
                if await price_containers.count() > 0:
                    price_container = price_containers.nth(0)
                    price_text = (await price_container.inner_text()).strip()
                    # Clean price (remove commas)
                    property_data['price'] = price_text.replace(',', '')
                else:
                    property_data['price'] = None
                    
            except Exception as e:
                logger.warning(f"Could not extract currency and price: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Ref from first p with strong tag
            try:
                p_elements = new_page.locator('p.elementor-heading-title.elementor-size-default')
                ref_found = False
                for i in range(await p_elements.count()):
                    p_element = p_elements.nth(i)
                    strong_element = p_element.locator('strong')
                    if await strong_element.count() > 0:
                        property_data['ref'] = (await strong_element.inner_text()).strip()
                        ref_found = True
                        break
                
                if not ref_found:
                    property_data['ref'] = None
            except Exception as e:
                logger.warning(f"Could not extract ref: {e}")
                property_data['ref'] = None
            
            # Property tags (bedrooms, bathrooms, size)
            try:
                property_tags_container = new_page.locator('div.property-tags-container')
                
                # Bedrooms
                bedrooms_li = property_tags_container.locator('li.bedrooms')
                if await bedrooms_li.count() > 0:
                    bedrooms_text = (await bedrooms_li.inner_text()).strip()
                    bedroom_match = re.search(r'(\d+)', bedrooms_text)
                    property_data['bedrooms'] = bedroom_match.group(1) if bedroom_match else bedrooms_text
                else:
                    property_data['bedrooms'] = None
                
                # Bathrooms
                bathrooms_li = property_tags_container.locator('li.bathrooms')
                if await bathrooms_li.count() > 0:
                    bathrooms_text = (await bathrooms_li.inner_text()).strip()
                    bathroom_match = re.search(r'(\d+)', bathrooms_text)
                    property_data['bathrooms'] = bathroom_match.group(1) if bathroom_match else bathrooms_text
                else:
                    property_data['bathrooms'] = None
                
                # Size
                size_li = property_tags_container.locator('li.total_area')
                if await size_li.count() > 0:
                    size_text = (await size_li.inner_text()).strip()
                    size_match = re.search(r'(\d+)', size_text)
                    property_data['size'] = size_match.group(1) if size_match else size_text
                else:
                    property_data['size'] = None
                
            except Exception as e:
                logger.warning(f"Could not extract property tags: {e}")
                property_data['bedrooms'] = None
                property_data['bathrooms'] = None
                property_data['size'] = None
            
            # Property description
            try:
                desc_container = new_page.locator('div.elementor-element.elementor-element-bc1d0fe.elementor-widget.elementor-widget-text-editor div.elementor-widget-container')
                if await desc_container.count() > 0:
                    property_data['property_description'] = (await desc_container.inner_text()).strip()
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract property description: {e}")
                property_data['property_description'] = None
            
            # Contact number
            try:
                tel_links = new_page.locator('a[href^="tel:"]')
                if await tel_links.count() > 0:
                    tel_href = await tel_links.nth(0).get_attribute('href')
                    if tel_href and tel_href.startswith('tel:'):
                        property_data['contact_num'] = tel_href.replace('tel:', '')
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Image links
            try:
                image_links = []
                lightbox_elements = new_page.locator('a[data-elementor-open-lightbox="yes"]')
                image_count = min(await lightbox_elements.count(), 10)
                
                for i in range(image_count):
                    href = await lightbox_elements.nth(i).get_attribute('href')
                    if href and href.startswith('http'):
                        image_links.append(href)
                
                unique_images = list(set(image_links))
                property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
            except Exception as e:
                logger.warning(f"Could not extract images: {e}")
                property_data['image_links'] = json.dumps([])
            
            logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
            return property_data
            
        finally:
            try:
                if not new_page.is_closed():
                    await new_page.close()
            except Exception as cleanup_error:
                logger.warning(f"Error closing page for listing: {cleanup_error}")
            
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


async def scrape_page_worker(browser, page_url, worker_id, viewports):
    """
    Worker to scrape a single page with its own browser context
    
    Args:
        browser: Browser instance
        page_url: URL of the page to scrape
        worker_id: ID of the worker for logging
        viewports: List of viewport sizes to choose from
        
    Returns:
        List of scraped property data
    """
    context = None
    page = None
    
    try:
        logger.info(f"[Worker {worker_id}] Starting to scrape: {page_url}")
        
        # Create context for this worker
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport=random.choice(viewports)
        )
        page = await context.new_page()
        
        # Navigate to the page
        max_retries = 3
        for attempt in range(max_retries):
            try:
                if attempt > 0:
                    delay = random.uniform(2, 5)
                    await asyncio.sleep(delay)
                
                response = await page.goto(page_url, wait_until='networkidle', timeout=60000)
                
                if response and response.status == 403:
                    logger.warning(f"[Worker {worker_id}] 403 Forbidden (attempt {attempt + 1})")
                    if attempt < max_retries - 1:
                        continue
                    else:
                        return []
                
                await page.wait_for_load_state('networkidle')
                
                try:
                    await page.wait_for_selector('div.fs-property-click', state='visible', timeout=15000)
                    logger.info(f"[Worker {worker_id}] Property elements loaded successfully")
                except Exception as wait_error:
                    logger.warning(f"[Worker {worker_id}] Timeout waiting for property elements: {wait_error}")
                
                await asyncio.sleep(random.uniform(2, 4))
                break
                
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"[Worker {worker_id}] Attempt {attempt + 1} failed: {e}. Retrying...")
                    await asyncio.sleep(2 * (attempt + 1))
                else:
                    logger.error(f"[Worker {worker_id}] All attempts failed: {e}")
                    return []
        
        # Get property URLs from current page
        property_elements = page.locator('div.fs-property-click')
        property_count = await property_elements.count()
        
        if property_count == 0:
            logger.warning(f"[Worker {worker_id}] No property elements found")
            return []
        
        logger.info(f"[Worker {worker_id}] Found {property_count} properties")
        
        # Get listing URLs
        listing_urls = []
        for i in range(property_count):
            try:
                data_url = await property_elements.nth(i).get_attribute('data-url')
                if data_url:
                    if not data_url.startswith('http'):
                        data_url = f"https://franksalt.com.mt{data_url}"
                    listing_urls.append(data_url)
            except Exception as e:
                logger.warning(f"[Worker {worker_id}] Could not get data-url for property {i + 1}: {e}")
        
        logger.info(f"[Worker {worker_id}] Collected {len(listing_urls)} listing URLs")
        
        # Scrape listings in batches of 3
        all_results = []
        batch_size = 5
        
        for batch_start in range(0, len(listing_urls), batch_size):
            batch_end = min(batch_start + batch_size, len(listing_urls))
            batch_urls = listing_urls[batch_start:batch_end]
            
            logger.info(f"[Worker {worker_id}] Processing batch {batch_start + 1}-{batch_end} of {len(listing_urls)}")
            
            tasks = [scrape_single_listing(context, url) for url in batch_urls]
            batch_results = await asyncio.gather(*tasks)
            
            for result in batch_results:
                if result:
                    all_results.append(result)
            
            # Save batch data
            if batch_results:
                valid_results = [r for r in batch_results if r]
                if valid_results:
                    save_to_csv(valid_results)
                    save_to_json(valid_results)
            
            # Delay between batches
            delay = random.uniform(3, 6)
            logger.info(f"[Worker {worker_id}] Waiting {delay:.1f} seconds before next batch...")
            await asyncio.sleep(delay)
        
        logger.info(f"[Worker {worker_id}] Completed scraping. Total properties: {len(all_results)}")
        return all_results
        
    except Exception as e:
        logger.error(f"[Worker {worker_id}] Error scraping page: {e}", exc_info=True)
        return []
    finally:
        try:
            if context:
                for p in context.pages:
                    if not p.is_closed():
                        await p.close()
                await context.close()
        except Exception as cleanup_error:
            logger.warning(f"[Worker {worker_id}] Error during cleanup: {cleanup_error}")


async def scrape_frank_salt():
    """
    Scrape Frank Salt properties using 3 worker browsers to scrape pages in parallel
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
                '--disable-accelerated-2d-canvas',
                '--no-first-run',
                '--no-zygote',
                '--disable-gpu',
                '--disable-features=TranslateUI',
                '--disable-background-timer-throttling',
                '--disable-backgrounding-occluded-windows',
                '--disable-renderer-backgrounding',
                '--disable-web-security',
                '--disable-features=VizDisplayCompositor',
                '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            ]
        )
        
        viewports = [
            {'width': 1920, 'height': 1080},
            {'width': 1366, 'height': 768},
            {'width': 1440, 'height': 900},
            {'width': 1536, 'height': 864}
        ]
        
        try:
            # First, get pagination info
            logger.info("Getting pagination info...")
            temp_context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                viewport=random.choice(viewports)
            )
            temp_page = await temp_context.new_page()
            
            await temp_page.goto(FRANK_SALT_URL, wait_until='networkidle', timeout=60000)
            await temp_page.wait_for_load_state('networkidle')
            
            try:
                await temp_page.wait_for_selector('div.fs-property-click', state='visible', timeout=15000)
            except:
                pass
            
            # Get pagination links
            pagination_links = temp_page.locator('li.paginationjs-page a')
            pagination_count = await pagination_links.count()
            
            page_urls = [FRANK_SALT_URL]
            
            if pagination_count > 0:
                max_page = 1
                for i in range(pagination_count):
                    try:
                        page_text = await pagination_links.nth(i).inner_text()
                        page_num = int(page_text.strip())
                        max_page = max(max_page, page_num)
                    except:
                        continue
                
                logger.info(f"Found {max_page} pages to scrape")
                
                # Build page URLs
                base_url = FRANK_SALT_URL.split('?')[0]
                params = FRANK_SALT_URL.split('?')[1] if '?' in FRANK_SALT_URL else ''
                
                for page_num in range(2, max_page + 1):
                    if params:
                        page_url = f"{base_url}?{params}&pg={page_num}"
                    else:
                        page_url = f"{base_url}?pg={page_num}"
                    page_urls.append(page_url)
            else:
                logger.info("Only 1 page found")
            
            await temp_context.close()
            
            logger.info(f"Total pages to scrape: {len(page_urls)}")
            
            # Create queue for pages
            page_queue = asyncio.Queue()
            for url in page_urls:
                await page_queue.put(url)
            
            # Worker function
            async def worker(worker_id):
                all_data = []
                while not page_queue.empty():
                    try:
                        page_url = await page_queue.get()
                        results = await scrape_page_worker(browser, page_url, worker_id, viewports)
                        all_data.extend(results)
                        
                        # Delay after finishing a page
                        page_delay = random.uniform(5, 10)
                        logger.info(f"[Worker {worker_id}] Page completed. Waiting {page_delay:.1f} seconds...")
                        await asyncio.sleep(page_delay)
                        
                    except Exception as e:
                        logger.error(f"[Worker {worker_id}] Error in worker: {e}")
                    finally:
                        page_queue.task_done()
                
                return all_data
            
            # Start 3 workers
            num_workers = 3
            logger.info(f"Starting {num_workers} workers to scrape pages in parallel...")
            
            worker_tasks = [worker(i + 1) for i in range(num_workers)]
            all_results = await asyncio.gather(*worker_tasks)
            
            total_properties = sum(len(results) for results in all_results)
            logger.info(f"Scraping completed! Total properties scraped: {total_properties}")
            
        except Exception as e:
            logger.error(f"Error during Frank Salt scraping: {e}", exc_info=True)
            raise
        finally:
            await browser.close()


def save_to_csv(data, filename='frank_salt_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    file_exists = filepath.exists()
    
    standard_columns = [
        'listing_url', 'external_id', 'location', 'title', 'property_type', 'bedrooms', 'bathrooms',
        'size', 'currency', 'price', 'property_description', 'contact_num', 'ref',
        'image_links', 'scraped_at'
    ]
    
    existing_headers = []
    if file_exists:
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            existing_headers = reader.fieldnames if reader.fieldnames else []
    
    current_keys = set()
    for item in data:
        current_keys.update(item.keys())
    
    if existing_headers:
        fieldnames = existing_headers
    else:
        fieldnames = []
        for col in standard_columns:
            if col in current_keys:
                fieldnames.append(col)
    
    if file_exists:
        with open(filepath, 'a', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            for item in data:
                writer.writerow(item)
    else:
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            for item in data:
                writer.writerow(item)
    
    logger.info(f"Saved {len(data)} records to {filepath}")


def save_to_json(data, filename='frank_salt_listings.json'):
    """Save property data to JSON file"""
    if not data:
        logger.warning("No data to save to JSON")
        return
    
    filepath = DATA_DIR / filename
    
    existing_data = []
    if filepath.exists():
        with open(filepath, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
    
    existing_data.extend(data)
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(existing_data, f, indent=2, ensure_ascii=False)
    
    logger.info(f"Saved {len(data)} records to {filepath} (total: {len(existing_data)})")


def clear_data_files():
    """Clear existing CSV and JSON files at the start of a new run"""
    csv_file = DATA_DIR / 'frank_salt_listings.csv'
    json_file = DATA_DIR / 'frank_salt_listings.json'
    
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
                
                # Property description
                try:
                    desc_container = page.locator('div.elementor-element.elementor-element-bc1d0fe.elementor-widget.elementor-widget-text-editor div.elementor-widget-container')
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
    asyncio.run(scrape_frank_salt())
