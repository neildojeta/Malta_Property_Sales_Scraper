"""
Bazaraki Cyprus scraper using Playwright with scrape.do proxy
# 2 Workers processing different pages in parallel
# Batch scraping with 5 listings at a time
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
sys.path.append(str(Path(__file__).parent.parent.parent))

from src.config import BAZARAKI_URL, SCRAPE_API_KEY
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright

logger = get_logger('bazaraki')

# Create data directory
DATA_DIR = Path(__file__).parent.parent.parent / 'data' / 'cyprus_data'
DATA_DIR.mkdir(exist_ok=True, parents=True)


def clear_data_files():
    """Clear existing CSV and JSON files at the start of a new run"""
    csv_file = DATA_DIR / 'bazaraki_listings.csv'
    json_file = DATA_DIR / 'bazaraki_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")


def load_existing_urls():
    """Load existing listing URLs from CSV"""
    csv_file = DATA_DIR / 'bazaraki_listings.csv'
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


def save_to_csv(data, filename='bazaraki_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    file_exists = filepath.exists()
    
    standard_columns = [
        'listing_url', 'external_id', 'title', 'property_type', 'city', 'region',
        'price', 'currency', 'size', 'bedrooms', 'bathrooms', 'ref',
        'property_description', 'contact_num', 'image_links', 'scraped_at'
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


def save_to_json(data, filename='bazaraki_listings.json'):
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
        
        # Title from h1.title-announcement
        try:
            title_h1 = page.locator('h1.title-announcement')
            if await title_h1.count() > 0:
                property_data['title'] = (await title_h1.inner_text()).strip()
                logger.info(f"Title: {property_data['title']}")
            else:
                property_data['title'] = None
        except Exception as e:
            logger.warning(f"Error extracting title: {e}")
            property_data['title'] = None
        
        # External ID from listing_url
        try:
            # "https://www.bazaraki.com/adv/6087374_3-bedroom-apartment-for-sale/" -> "/adv/6087374_3-bedroom-apartment-for-sale/"
            external_id = listing_url.replace('https://www.bazaraki.com', '').replace('http://www.bazaraki.com', '')
            property_data['external_id'] = external_id
            logger.info(f"External ID: {external_id}")
        except Exception as e:
            logger.warning(f"Error extracting external_id: {e}")
            property_data['external_id'] = None
        
        # City and region from span[itemprop="address"]
        try:
            address_span = page.locator('span[itemprop="address"]')
            if await address_span.count() > 0:
                address_text = (await address_span.inner_text()).strip()
                # "Limassol, Limassol - Agios Ioannis" -> city=Limassol, region=Limassol - Agios Ioannis
                if ',' in address_text:
                    parts = address_text.split(',', 1)
                    property_data['city'] = parts[0].strip()
                    property_data['region'] = parts[1].strip() if len(parts) > 1 else None
                else:
                    property_data['city'] = address_text
                    property_data['region'] = None
                logger.info(f"City: {property_data['city']}, Region: {property_data['region']}")
            else:
                property_data['city'] = None
                property_data['region'] = None
        except Exception as e:
            logger.warning(f"Error extracting city/region: {e}")
            property_data['city'] = None
            property_data['region'] = None
        
        # Currency and price from meta tags inside div.announcement-price__cost
        try:
            price_div = page.locator('div.announcement-price__cost')
            
            # Currency from meta[itemprop="priceCurrency"]
            currency_meta = price_div.locator('meta[itemprop="priceCurrency"]')
            if await currency_meta.count() > 0:
                property_data['currency'] = await currency_meta.get_attribute('content')
            else:
                property_data['currency'] = None
            
            # Price from meta[itemprop="price"]
            price_meta = price_div.locator('meta[itemprop="price"]')
            if await price_meta.count() > 0:
                price_value = await price_meta.get_attribute('content')
                property_data['price'] = price_value
            else:
                property_data['price'] = None
            
            logger.info(f"Currency: {property_data['currency']}, Price: {property_data['price']}")
        except Exception as e:
            logger.warning(f"Error extracting currency/price: {e}")
            property_data['currency'] = None
            property_data['price'] = None
        
        # Ref from listing_url
        try:
            # "https://www.bazaraki.com/adv/6087374_3-bedroom-apartment-for-sale/" -> "6087374"
            ref_match = re.search(r'/adv/(\d+)_', listing_url)
            if ref_match:
                property_data['ref'] = ref_match.group(1)
                logger.info(f"Ref: {property_data['ref']}")
            else:
                property_data['ref'] = None
        except Exception as e:
            logger.warning(f"Error extracting ref: {e}")
            property_data['ref'] = None
        
        # Property type from ul.chars-column
        try:
            chars_ul = page.locator('ul.chars-column')
            lis = chars_ul.locator('li')
            li_count = await lis.count()
            
            property_data['property_type'] = None
            
            for i in range(li_count):
                li = lis.nth(i)
                key_span = li.locator('span.key-chars')
                
                if await key_span.count() > 0:
                    key_text = (await key_span.inner_text()).strip()
                    
                    if 'Type:' in key_text or 'Land type:' in key_text:
                        if 'Type:' in key_text and 'Land type:' not in key_text:
                            # Get from <a> class value-chars
                            value_a = li.locator('a.value-chars')
                            if await value_a.count() > 0:
                                property_data['property_type'] = (await value_a.inner_text()).strip()
                        else:
                            # Get from span class value-chars
                            value_span = li.locator('span.value-chars')
                            if await value_span.count() > 0:
                                property_data['property_type'] = (await value_span.inner_text()).strip()
                        break
            
            logger.info(f"Property type: {property_data['property_type']}")
        except Exception as e:
            logger.warning(f"Error extracting property_type: {e}")
            property_data['property_type'] = None
        
        # Size from ul.chars-column (Plot area or Property area)
        try:
            chars_ul = page.locator('ul.chars-column')
            lis = chars_ul.locator('li')
            li_count = await lis.count()
            
            property_data['size'] = None
            plot_area_found = False
            
            for i in range(li_count):
                li = lis.nth(i)
                key_span = li.locator('span.key-chars')
                
                if await key_span.count() > 0:
                    key_text = (await key_span.inner_text()).strip()
                    
                    # Prioritize Plot area over Property area
                    if 'Plot area:' in key_text:
                        value_a = li.locator('a.value-chars')
                        if await value_a.count() > 0:
                            size_text = (await value_a.inner_text()).strip()
                            # Extract only numerical value
                            size_match = re.search(r'(\d+(?:\.\d+)?)', size_text)
                            property_data['size'] = size_match.group(1) if size_match else None
                            plot_area_found = True
                            break
                    elif 'Property area:' in key_text and not plot_area_found:
                        value_a = li.locator('a.value-chars')
                        if await value_a.count() > 0:
                            size_text = (await value_a.inner_text()).strip()
                            # Extract only numerical value
                            size_match = re.search(r'(\d+(?:\.\d+)?)', size_text)
                            property_data['size'] = size_match.group(1) if size_match else None
            
            logger.info(f"Size: {property_data['size']}")
        except Exception as e:
            logger.warning(f"Error extracting size: {e}")
            property_data['size'] = None
        
        # Bedrooms from ul.chars-column
        try:
            chars_ul = page.locator('ul.chars-column')
            lis = chars_ul.locator('li')
            li_count = await lis.count()
            
            property_data['bedrooms'] = None
            
            for i in range(li_count):
                li = lis.nth(i)
                key_span = li.locator('span.key-chars')
                
                if await key_span.count() > 0:
                    key_text = (await key_span.inner_text()).strip()
                    
                    if 'Bedrooms:' in key_text:
                        value_a = li.locator('a.value-chars')
                        if await value_a.count() > 0:
                            property_data['bedrooms'] = (await value_a.inner_text()).strip()
                        break
            
            logger.info(f"Bedrooms: {property_data['bedrooms']}")
        except Exception as e:
            logger.warning(f"Error extracting bedrooms: {e}")
            property_data['bedrooms'] = None
        
        # Bathrooms from ul.chars-column
        try:
            chars_ul = page.locator('ul.chars-column')
            lis = chars_ul.locator('li')
            li_count = await lis.count()
            
            property_data['bathrooms'] = None
            
            for i in range(li_count):
                li = lis.nth(i)
                key_span = li.locator('span.key-chars')
                
                if await key_span.count() > 0:
                    key_text = (await key_span.inner_text()).strip()
                    
                    if 'Bathrooms:' in key_text:
                        value_span = li.locator('span.value-chars')
                        if await value_span.count() > 0:
                            property_data['bathrooms'] = (await value_span.inner_text()).strip()
                        break
            
            logger.info(f"Bathrooms: {property_data['bathrooms']}")
        except Exception as e:
            logger.warning(f"Error extracting bathrooms: {e}")
            property_data['bathrooms'] = None
        
        # Property description from div.js-description p tags
        try:
            desc_div = page.locator('div.js-description')
            ps = desc_div.locator('p')
            p_count = await ps.count()
            
            description_parts = []
            for i in range(p_count):
                p_text = (await ps.nth(i).inner_text()).strip()
                if p_text:
                    description_parts.append(p_text)
            
            property_data['property_description'] = ' '.join(description_parts) if description_parts else None
            logger.info(f"Description length: {len(property_data['property_description']) if property_data['property_description'] else 0} characters")
        except Exception as e:
            logger.warning(f"Error extracting property description: {e}")
            property_data['property_description'] = None
        
        # Contact number from WhatsApp link
        try:
            whatsapp_link = page.locator('a.btn-author.announcement-text-message__button._whatsapp.js-messenger')
            if await whatsapp_link.count() > 0:
                href = await whatsapp_link.get_attribute('href')
                if href and 'phone=' in href:
                    # "https://api.whatsapp.com/send?phone=+12405132365&text=..." -> "+12405132365"
                    phone_match = re.search(r'phone=([^&]+)', href)
                    if phone_match:
                        property_data['contact_num'] = phone_match.group(1)
                        logger.info(f"Contact number: {property_data['contact_num']}")
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            else:
                property_data['contact_num'] = None
        except Exception as e:
            logger.warning(f"Error extracting contact number: {e}")
            property_data['contact_num'] = None
        
        # Image links from img.announcement__images-item.js-image-show-full (limit to 5)
        try:
            image_links = []
            images = page.locator('img.announcement__images-item.js-image-show-fulljs-image-show-full')
            img_count = await images.count()
            logger.info(f"Found {img_count} images")
            
            for i in range(min(img_count, 5)):
                try:
                    src = await images.nth(i).get_attribute('data-src')
                    if src:
                        image_links.append(src)
                except Exception as e:
                    logger.warning(f"Error extracting image {i}: {e}")
            
            property_data['image_links'] = json.dumps(image_links) if image_links else json.dumps([])
            logger.info(f"Collected {len(image_links)} images")
        except Exception as e:
            logger.warning(f"Error extracting images: {e}")
            property_data['image_links'] = json.dumps([])
        
        logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
        return property_data
        
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


async def scrape_page(context, page_url, existing_urls, batch_size=1):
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
        
        # Random delay before navigating
        # await asyncio.sleep(random.uniform(2, 4))
        
        await page.goto(page_url, wait_until='domcontentloaded', timeout=60000)
        # await page.wait_for_load_state('networkidle', timeout=30000)
        
        # Random human-like delay
        await asyncio.sleep(2)
        
        # Check if listing links exist
        try:
            await page.wait_for_selector('a.advert__content-title', state='visible', timeout=10000)
        except:
            logger.warning(f"No listings found on page: {page_url}")
            if page:
                await page.close()
            return 0
        
        # Find all listing links
        listing_links = page.locator('a.advert__content-title')
        link_count = await listing_links.count()
        logger.info(f"Found {link_count} listings on {page_url}")
        
        # Collect all listing URLs
        listing_urls = []
        for i in range(link_count):
            try:
                href = await listing_links.nth(i).get_attribute('href')
                if href:
                    # Attach to base URL if needed
                    if not href.startswith('http'):
                        full_url = urljoin('https://www.bazaraki.com', href)
                    else:
                        full_url = href
                    listing_urls.append(full_url)
            except Exception as e:
                logger.warning(f"Error getting href for listing {i}: {e}")
        
        logger.info(f"Collected {len(listing_urls)} listing URLs")
        
        scraped_count = 0
        
        # Process listings in batches
        for batch_start in range(0, len(listing_urls), batch_size):
            batch_end = min(batch_start + batch_size, len(listing_urls))
            batch_urls = listing_urls[batch_start:batch_end]
            logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {len(listing_urls)} on {page_url}")
            
            # Open all pages in the batch simultaneously
            open_tasks = []
            for idx, url in enumerate(batch_urls):
                async def open_listing(listing_url, index, max_retries=3):
                    listing_page = None
                    for attempt in range(max_retries):
                        try:
                            if listing_page:
                                await listing_page.close()
                            
                            listing_page = await context.new_page()
                            
                            # Random delay before opening listing
                            await asyncio.sleep(2)
                            
                            await listing_page.goto(listing_url, wait_until='domcontentloaded', timeout=60000)
                            await asyncio.sleep(2)
                            
                            # Wait for title to appear
                            try:
                                await listing_page.wait_for_selector('h1.title-announcement', state='visible', timeout=10000)
                            except Exception as title_error:
                                if attempt < max_retries - 1:
                                    logger.warning(f"Listing {index + 1}: Title not visible (attempt {attempt + 1}/{max_retries}), retrying...")
                                    continue
                                else:
                                    raise title_error
                            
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
                
                open_tasks.append(open_listing(url, batch_start + idx))
            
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
                        logger.info(f"Scraped listing {idx + 1}/{link_count}: {property_data.get('title', 'N/A')}")
                except Exception as e:
                    logger.error(f"Error saving listing {idx + 1}: {e}")
                finally:
                    try:
                        await listing_page.close()
                    except:
                        pass
            
            # Small delay between batches
            if batch_end < len(listing_urls):
                await asyncio.sleep(30)
        
        logger.info(f"Completed {page_url}: Scraped {scraped_count}/{len(listing_urls)} listings")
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
    Worker function that opens its own browser and scrapes a page with 5 parallel listings
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        worker_id: ID of the worker
        
    Returns:
        Number of listings scraped
    """
    async with async_playwright() as p:
        # Configure scrape.do proxy
        proxy = {
            'server': 'http://proxy.scrape.do:8080',
            'username': SCRAPE_API_KEY,
            'password': ''
        }
        
        browser = await p.chromium.launch(
            headless=False,
            proxy=proxy,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--disable-features=IsolateOrigins,site-per-process',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--disable-web-security',
                '--disable-features=VizDisplayCompositor',
                '--ignore-certificate-errors'
            ]
        )
        
        viewports = [
            {'width': 1920, 'height': 1080},
            {'width': 1366, 'height': 768},
            {'width': 1440, 'height': 900},
            {'width': 1536, 'height': 864}
        ]
        
        user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0'
        ]
        
        try:
            context = await browser.new_context(
                user_agent=random.choice(user_agents),
                viewport=random.choice(viewports),
                locale='en-US',
                timezone_id='Europe/Nicosia',
                permissions=['geolocation'],
                geolocation={'latitude': 35.1264, 'longitude': 33.4299},
                extra_http_headers={
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                    'Accept-Encoding': 'gzip, deflate, br',
                    'DNT': '1',
                    'Connection': 'keep-alive',
                    'Upgrade-Insecure-Requests': '1'
                }
            )
            
            scraped_count = await scrape_page(context, page_url, existing_urls, batch_size=1)
            
            logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings scraped")
            
            await context.close()
            return scraped_count
            
        except Exception as e:
            logger.error(f"Worker {worker_id} error on {page_url}: {e}", exc_info=True)
            return 0
        finally:
            await browser.close()


async def scrape_bazaraki():
    """
    Scrape Bazaraki Cyprus properties using 2 workers, each with its own browser, scraping different pages
    Workers are independent - when one finishes, it immediately moves to the next available page
    Each worker processes listings in batches of 5 at a time
    Automatically stops when no more listings are found
    """
    # Clear existing data files at the start
    clear_data_files()
    
    # Load existing URLs (will be empty after clearing, but used for in-session duplicate checking)
    existing_urls = load_existing_urls()
    
    # Base URL pattern
    base_url = BAZARAKI_URL.split('?')[0] + '?page='
    
    # Shared page counter and stop flag
    current_page = 40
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


if __name__ == "__main__":
    asyncio.run(scrape_bazaraki())
