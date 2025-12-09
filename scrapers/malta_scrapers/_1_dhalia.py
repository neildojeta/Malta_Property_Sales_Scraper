"""
Dhalia Malta scraper using Playwright
# With Duplicate Checker
# 2 Workers, 5 batch/worker
# Still don't have monthly checker and weekly status check functions
"""
import sys
import asyncio
import random
import csv
import json
import re
from pathlib import Path
from datetime import datetime

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import DHALIA_URL
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('dhalia')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


DATA_DIR.mkdir(exist_ok=True)


def clear_data_files():
    """Clear existing CSV and JSON files at the start of a new run"""
    csv_file = DATA_DIR / 'dhalia_listings.csv'
    json_file = DATA_DIR / 'dhalia_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")


def load_existing_urls():
    """Load existing listing URLs from CSV"""
    csv_file = DATA_DIR / 'dhalia_listings.csv'
    existing_urls = set()
    
    if csv_file.exists():
        try:
            with open(csv_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if 'listing_url' in row and row['listing_url']:
                        existing_urls.add(row['listing_url'])
            logger.info(f"Loaded {len(existing_urls)} existing URLs from CSV")
        except Exception as e:
            logger.warning(f"Error loading existing URLs: {e}")
    
    return existing_urls


def save_to_csv(data, filename='dhalia_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    file_exists = filepath.exists()
    
    standard_columns = [
        'listing_url', 'external_id', 'title', 'property_type', 'location', 
        'price', 'currency', 'size', 'bedrooms', 'bathrooms',
        'property_description', 'ref', 'contact_num', 'image_links', 'scraped_at'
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
        fieldnames = [col for col in standard_columns if col in current_keys]
    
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


def save_to_json(data, filename='dhalia_listings.json'):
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


async def scrape_listing(page, listing_url, existing_urls):
    """
    Scrape a single listing page
    
    Args:
        page: Playwright page object
        listing_url: URL of the listing
        existing_urls: Set of already scraped URLs
        
    Returns:
        Property data dictionary or None
    """
    try:
        # Check if URL already exists
        if listing_url in existing_urls:
            logger.info(f"Listing already exists, skipping: {listing_url}")
            return None
        
        logger.info(f"Scraping listing: {listing_url}")
        
        # Wait for content to load
        await asyncio.sleep(2)
        
        property_data = {
            'listing_url': listing_url,
            'scraped_at': datetime.now().isoformat()
        }
        
        # External ID: format from URL
        try:
            # "https://www.dhalia.com/buy/gozo-il-qala/farmhouse/P000251649" -> "gozo-il-qala/farmhouse/P000251649"
            external_id = listing_url.replace('https://www.dhalia.com/buy/', '').replace('http://www.dhalia.com/buy/', '')
            property_data['external_id'] = external_id
            # logger.info(f"External ID: {external_id}")
        except Exception as e:
            logger.warning(f"Error extracting external_id: {e}")
            property_data['external_id'] = None
        
        # Title from h1
        try:
            title_h1 = page.locator('h1.sc-1ac5feba-2.jMIjCF')
            if await title_h1.count() > 0:
                property_data['title'] = (await title_h1.inner_text()).strip()
                # logger.info(f"Title: {property_data['title']}")
            else:
                property_data['title'] = None
        except Exception as e:
            logger.warning(f"Error extracting title: {e}")
            property_data['title'] = None
        
        # Property type from title
        try:
            if property_data.get('title'):
                # "Farmhouse | Gozo Il-Qala" -> "Farmhouse"
                property_type = property_data['title'].split('|')[0].strip()
                property_data['property_type'] = property_type
                # logger.info(f"Property type: {property_type}")
            else:
                property_data['property_type'] = None
        except Exception as e:
            logger.warning(f"Error extracting property_type: {e}")
            property_data['property_type'] = None
        
        # Get all span.sc-1ac5feba-6.bqfSBW elements
        try:
            spans = page.locator('span.sc-1ac5feba-6.bqfSBW')
            span_count = await spans.count()
            # logger.info(f"Found {span_count} info spans")
            
            # 1st span: currency and price (in <b> tag, not nested span)
            if span_count > 0:
                price_b = spans.nth(0).locator('b')
                if await price_b.count() > 0:
                    price_text = (await price_b.inner_text()).strip()
                    # "€1,350,000" -> currency: EUR, price: 1350000
                    property_data['currency'] = 'EUR' if '€' in price_text else None
                    price_clean = re.sub(r'[^\d]', '', price_text)
                    property_data['price'] = price_clean if price_clean else None
                    # logger.info(f"Price: {property_data['price']} {property_data['currency']}")
                else:
                    property_data['currency'] = None
                    property_data['price'] = None
            else:
                property_data['currency'] = None
                property_data['price'] = None
            
            # 2nd span: location (nested span)
            if span_count > 1:
                location_span = spans.nth(1).locator('span').last
                if await location_span.count() > 0:
                    property_data['location'] = (await location_span.inner_text()).strip()
                    # logger.info(f"Location: {property_data['location']}")
                else:
                    property_data['location'] = None
            else:
                property_data['location'] = None
            
            # 3rd span: ref (nested span)
            if span_count > 2:
                ref_span = spans.nth(2).locator('span').last
                if await ref_span.count() > 0:
                    property_data['ref'] = (await ref_span.inner_text()).strip()
                    # logger.info(f"Ref: {property_data['ref']}")
                else:
                    property_data['ref'] = None
            else:
                property_data['ref'] = None
            
            # 4th span: size (nested span, only numerical)
            if span_count > 3:
                size_span = spans.nth(3).locator('span').last
                if await size_span.count() > 0:
                    size_text = (await size_span.inner_text()).strip()
                    size_match = re.search(r'(\d+)', size_text)
                    property_data['size'] = size_match.group(1) if size_match else None
                    # logger.info(f"Size: {property_data['size']}")
                else:
                    property_data['size'] = None
            else:
                property_data['size'] = None
            
            # 5th span: bedrooms (nested span, only numerical)
            if span_count > 4:
                bed_span = spans.nth(4).locator('span').last
                if await bed_span.count() > 0:
                    bed_text = (await bed_span.inner_text()).strip()
                    bed_match = re.search(r'(\d+)', bed_text)
                    property_data['bedrooms'] = bed_match.group(1) if bed_match else None
                    # logger.info(f"Bedrooms: {property_data['bedrooms']}")
                else:
                    property_data['bedrooms'] = None
            else:
                property_data['bedrooms'] = None
            
            # 6th span: bathrooms (nested span, only numerical)
            if span_count > 5:
                bath_span = spans.nth(5).locator('span').last
                if await bath_span.count() > 0:
                    bath_text = (await bath_span.inner_text()).strip()
                    bath_match = re.search(r'(\d+)', bath_text)
                    property_data['bathrooms'] = bath_match.group(1) if bath_match else None
                    # logger.info(f"Bathrooms: {property_data['bathrooms']}")
                else:
                    property_data['bathrooms'] = None
            else:
                property_data['bathrooms'] = None
                
        except Exception as e:
            logger.warning(f"Error extracting property details: {e}")
            property_data['price'] = None
            property_data['currency'] = None
            property_data['location'] = None
            property_data['ref'] = None
            property_data['size'] = None
            property_data['bedrooms'] = None
            property_data['bathrooms'] = None
        
        # Property description from p inside section
        try:
            desc_section = page.locator('section.sc-ffe31ccc-3.hpANsz p')
            if await desc_section.count() > 0:
                property_data['property_description'] = (await desc_section.inner_text()).strip()
                # logger.info(f"Description length: {len(property_data['property_description'])} characters")
            else:
                property_data['property_description'] = None
        except Exception as e:
            logger.warning(f"Error extracting description: {e}")
            property_data['property_description'] = None
        
        # Image links from img with bgSVKi in class
        try:
            image_links = []
            images = page.locator('img[class*="bgSVKi"]')
            img_count = await images.count()
            # logger.info(f"Found {img_count} images with bgSVKi class")
            
            for i in range(img_count):
                try:
                    src = await images.nth(i).get_attribute('src')
                    if src:
                        image_links.append(src)
                except Exception as e:
                    logger.warning(f"Error extracting image {i}: {e}")
            
            property_data['image_links'] = json.dumps(image_links) if image_links else json.dumps([])
            # logger.info(f"Collected {len(image_links)} images")
        except Exception as e:
            logger.warning(f"Error extracting images: {e}")
            property_data['image_links'] = json.dumps([])
        
        # Contact number from p.sc-ffe31ccc-19.gniasb (first one is phone, second is email)
        try:
            contact_ps = page.locator('div.sc-ffe31ccc-16.jegOkd p.sc-ffe31ccc-19.gniasb')
            p_count = await contact_ps.count()
            # logger.info(f"Found {p_count} contact paragraphs")
            
            property_data['contact_num'] = None
            
            # Loop through all p tags to find the one with digits (phone number)
            for i in range(p_count):
                text = (await contact_ps.nth(i).inner_text()).strip()
                # logger.info(f"Contact p {i}: {text}")
                # Check if text contains digits (phone number)
                if re.search(r'\d', text) and '@' not in text:
                    # Format: remove all spaces and non-digit characters except +
                    phone_clean = re.sub(r'[^\d+]', '', text)
                    # If it doesn't start with +356, add it
                    if not phone_clean.startswith('+356'):
                        phone_clean = '+356' + phone_clean.replace('+', '')
                    property_data['contact_num'] = phone_clean
                    logger.info(f"Contact number found: {property_data['contact_num']}")
                    break
                    
            if not property_data['contact_num']:
                logger.warning("No phone number found in contact section")
        except Exception as e:
            logger.warning(f"Error extracting contact: {e}")
            property_data['contact_num'] = None
        
        logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
        return property_data
        
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


async def click_on_page(page, div_index, existing_urls):
    """
    Click on a specific div element on a page and scrape the listing
    
    Args:
        page: Playwright page object
        div_index: Index of the div to click
        existing_urls: Set of already scraped URLs
        
    Returns:
        Property data dictionary or None
    """
    try:
        # Wait for the divs to be present on the page
        await asyncio.sleep(15)
        await page.wait_for_selector('div.sc-b8435a50-3.gTTKSk', timeout=30000)
        
        # logger.info(f"Page task {div_index + 1}: Divs loaded, now looking for them")
        
        # Find all matching divs
        divs = page.locator('div.sc-b8435a50-3.gTTKSk')
        div_count = await divs.count()
        
        # logger.info(f"Page task {div_index + 1}: Found {div_count} divs")
        
        if div_index < div_count:
            # logger.info(f"Page task {div_index + 1}: Clicking on div {div_index + 1}")
            
            # Get current URL before click
            before_url = page.url
            
            # Click the div
            await divs.nth(div_index).click()
            
            # Wait for URL to change or for a short timeout
            try:
                await page.wait_for_url(lambda url: url != before_url, timeout=5000)
            except:
                # URL might not change, wait a bit and get current URL
                await asyncio.sleep(2)
            
            listing_url = page.url
            logger.info(f"Page task {div_index + 1}: Successfully clicked div {div_index + 1}, URL: {listing_url}")
            
            # Scrape the listing
            property_data = await scrape_listing(page, listing_url, existing_urls)
            
            if property_data:
                # Save immediately
                save_to_csv([property_data])
                save_to_json([property_data])
                # Add to existing URLs to avoid duplicates in this session
                existing_urls.add(listing_url)
            
            # Go back to the main page
            await page.go_back()
            await asyncio.sleep(2)
            
            return property_data
        else:
            logger.warning(f"Page task {div_index + 1}: Only {div_count} divs found, cannot click div {div_index + 1}")
            return None
            
    except Exception as e:
        logger.error(f"Page task {div_index + 1}: Error clicking div: {e}")
        return None


async def scrape_page(context, page_url, existing_urls, batch_size = 5):
    """
    Scrape listings from a single search results page in batches
    
    Args:
        context: Browser context
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        batch_size: Number of listings to scrape in parallel
        
    Returns:
        Number of listings scraped
    """
    page = None
    try:
        logger.info(f"Opening page: {page_url}")
        page = await context.new_page()
        await page.goto(page_url, wait_until='domcontentloaded', timeout=60000)
        await page.wait_for_load_state('domcontentloaded')
        await asyncio.sleep(10)
        
        # Check if listing divs exist
        try:
            await page.wait_for_selector('div.sc-b8435a50-3.gTTKSk', state='visible', timeout=10000)
        except:
            logger.warning(f"No listings found on page: {page_url}")
            if page:
                await page.close()
            return 0
        
        # Find all listing divs
        divs = page.locator('div.sc-b8435a50-3.gTTKSk')
        div_count = await divs.count()
        logger.info(f"Found {div_count} listings on {page_url}")
        
        scraped_count = 0
        
        # Process listings in batches
        for batch_start in range(0, div_count, batch_size):
            batch_end = min(batch_start + batch_size, div_count)
            logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {div_count} on {page_url}")
            
            # Open all pages in the batch simultaneously
            open_tasks = []
            for i in range(batch_start, batch_end):
                async def open_listing(index, max_retries=3):
                    listing_page = None
                    for attempt in range(max_retries):
                        try:
                            if listing_page:
                                await listing_page.close()
                            
                            listing_page = await context.new_page()
                            await listing_page.goto(page_url, wait_until='domcontentloaded', timeout=60000)
                            await asyncio.sleep(10)
                            
                            # Wait for divs with retry logic
                            try:
                                await listing_page.wait_for_selector('div.sc-b8435a50-3.gTTKSk', state='visible', timeout=10000)
                            except Exception as div_error:
                                if attempt < max_retries - 1:
                                    logger.warning(f"Listing {index + 1}: Divs not visible (attempt {attempt + 1}/{max_retries}), retrying...")
                                    continue
                                else:
                                    raise div_error
                            
                            divs_on_page = listing_page.locator('div.sc-b8435a50-3.gTTKSk')
                            
                            before_url = listing_page.url
                            await divs_on_page.nth(index).click()
                            
                            try:
                                await listing_page.wait_for_url(lambda url: url != before_url, timeout=5000)
                            except:
                                await asyncio.sleep(2)
                            
                            listing_url = listing_page.url
                            logger.info(f"Listing {index + 1}: Successfully opened on attempt {attempt + 1}")
                            return (listing_page, listing_url, index)
                            
                        except Exception as e:
                            if attempt < max_retries - 1:
                                logger.warning(f"Listing {index + 1}: Error on attempt {attempt + 1}/{max_retries}: {e}")
                                await asyncio.sleep(2)
                            else:
                                logger.error(f"Listing {index + 1}: Failed after {max_retries} attempts: {e}")
                                if listing_page:
                                    await listing_page.close()
                                return None
                    
                    return None
                
                open_tasks.append(open_listing(i))
            
            # Wait for all listings to open simultaneously
            pages_data = await asyncio.gather(*open_tasks)
            pages_data = [p for p in pages_data if p is not None]
            
            # Scrape all listings in the batch in parallel
            scrape_tasks = []
            for listing_page, listing_url, idx in pages_data:
                scrape_tasks.append(scrape_listing(listing_page, listing_url, existing_urls))
            
            results = await asyncio.gather(*scrape_tasks)
            
            # Save results and close pages
            for (listing_page, listing_url, idx), property_data in zip(pages_data, results):
                try:
                    if property_data:
                        save_to_csv([property_data])
                        save_to_json([property_data])
                        existing_urls.add(listing_url)
                        scraped_count += 1
                        logger.info(f"Scraped listing {idx + 1}/{div_count}: {property_data.get('title', 'N/A')}")
                except Exception as e:
                    logger.error(f"Error saving listing {idx + 1}: {e}")
                finally:
                    try:
                        await listing_page.close()
                    except:
                        pass
            
            # Small delay between batches
            if batch_end < div_count:
                await asyncio.sleep(2)
        
        logger.info(f"Completed {page_url}: Scraped {scraped_count}/{div_count} listings")
        return scraped_count
        
    except Exception as e:
        logger.error(f"Error scraping page {page_url}: {e}", exc_info=True)
        return 0
    finally:
        if page:
            try:
                await page.close()
            except:
                pass


async def worker_scrape_page(page_url, existing_urls, worker_id):
    """
    Worker function that opens its own browser and scrapes a page with 15 parallel listings
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        worker_id: ID of the worker
        
    Returns:
        Number of listings scraped
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu'
            ]
        )
        
        viewports = [
            {'width': 1920, 'height': 1080},
            {'width': 1366, 'height': 768},
            {'width': 1440, 'height': 900},
            {'width': 1536, 'height': 864}
        ]
        
        try:
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                viewport=random.choice(viewports)
            )
            
            scraped_count = await scrape_page(context, page_url, existing_urls, batch_size = 5)
            
            logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings scraped")
            
            await context.close()
            return scraped_count
            
        except Exception as e:
            logger.error(f"Worker {worker_id} error on {page_url}: {e}", exc_info=True)
            return 0
        finally:
            await browser.close()


async def scrape_dhalia():
    """
    Scrape Dhalia properties using 2 workers, each with its own browser, scraping different pages
    Workers are independent - when one finishes, it immediately moves to the next available page
    Each worker processes listings in batches of 15 at a time
    Automatically stops when no more listings are found (no page limit)
    """
    # Clear existing data files at the start
    clear_data_files()
    
    # Load existing URLs (will be empty after clearing, but used for in-session duplicate checking)
    existing_urls = load_existing_urls()
    
    # Base URL pattern
    base_url = "https://www.dhalia.com/search?type=buy&classificationType=commercial&page="
    
    # Shared page counter and stop flag
    current_page = 1
    stop_scraping = False
    page_lock = asyncio.Lock()
    
    total_scraped = 0
    
    async def worker(worker_id):
        """Worker that continuously processes pages from the queue"""
        nonlocal current_page, stop_scraping, total_scraped
        worker_total = 0
        
        while not stop_scraping:
            # Get next page number atomically
            async with page_lock:
                if stop_scraping:
                    break
                page_num = current_page
                current_page += 1
            
            page_url = f"{base_url}{page_num}"
            logger.info(f"Worker {worker_id} starting page {page_num}")
            
            try:
                # Scrape the page with its own browser
                scraped_count = await worker_scrape_page(page_url, existing_urls, worker_id)
                
                if scraped_count == 0:
                    logger.info(f"Worker {worker_id}: No listings on page {page_num}, stopping all workers")
                    stop_scraping = True
                    break
                
                worker_total += scraped_count
                total_scraped += scraped_count
                
                logger.info(f"Worker {worker_id} completed page {page_num}: {scraped_count} listings (Worker total: {worker_total})")
                
            except Exception as e:
                logger.error(f"Worker {worker_id} error on page {page_num}: {e}")
                continue
        
        logger.info(f"Worker {worker_id} finished with {worker_total} listings scraped")
        return worker_total
    
    # Launch 2 workers
    num_workers = 2
    logger.info(f"Starting {num_workers} workers")
    
    worker_tasks = [worker(worker_id=i+1) for i in range(num_workers)]
    worker_results = await asyncio.gather(*worker_tasks)
    
    logger.info(f"All workers completed")
    logger.info(f"Worker 1 scraped: {worker_results[0]} listings")
    logger.info(f"Worker 2 scraped: {worker_results[1]} listings")
    logger.info(f"Total properties scraped: {total_scraped}")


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
                
                # Property description from p inside section
                try:
                    desc_section = page.locator('section.sc-ffe31ccc-3.hpANsz p')
                    if await desc_section.count() > 0:
                        return (url, 200)
                    else:
                        return (url, 404)
                except Exception as e:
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
    asyncio.run(scrape_dhalia())
