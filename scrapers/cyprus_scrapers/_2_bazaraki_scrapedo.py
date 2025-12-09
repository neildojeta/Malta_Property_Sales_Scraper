"""
Bazaraki Cyprus scraper using Scrape.do API
# 2 Workers processing different pages in parallel
# Uses Scrape.do to bypass Cloudflare
"""
import sys
import asyncio
import csv
import json
import re
import requests
import urllib.parse
from pathlib import Path
from datetime import datetime
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent.parent))

from src.config import BAZARAKI_URL, SCRAPE_API_KEY
from scripts.p_logging import get_logger

logger = get_logger('bazaraki_scrapedo')

# Create data directory
DATA_DIR = Path(__file__).parent.parent.parent / 'data' / 'cyprus_data'
DATA_DIR.mkdir(exist_ok=True, parents=True)

# Thread lock for CSV file operations
csv_lock = threading.Lock()


def clear_data_files():
    """Clear existing CSV file at the start of a new run"""
    csv_file = DATA_DIR / 'bazaraki_listings.csv'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")


def load_existing_urls():
    """Load existing listing URLs from CSV file for deduplication during the run"""
    csv_file = DATA_DIR / 'bazaraki_listings.csv'
    existing_urls = set()
    
    if csv_file.exists():
        try:
            with csv_lock:
                with open(csv_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        if 'listing_url' in row and row['listing_url']:
                            existing_urls.add(row['listing_url'])
            logger.info(f"Loaded {len(existing_urls)} existing URLs from CSV for deduplication")
        except Exception as e:
            logger.warning(f"Error loading existing URLs: {e}")
    
    return existing_urls


def save_to_csv(data, filename='bazaraki_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    
    with csv_lock:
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


def fetch_page_with_scrapedo(url, max_retries=3):
    """
    Fetch a page using Scrape.do API
    
    Args:
        url: URL to fetch
        max_retries: Maximum number of retry attempts
        
    Returns:
        str: HTML content or None if failed
    """
    for attempt in range(max_retries):
        try:
            encoded_url = urllib.parse.quote(url)
            # Reduced wait time to 2 seconds for faster scraping
            scrape_url = f"https://api.scrape.do/?token={SCRAPE_API_KEY}&url={encoded_url}&render=true&waitUntil=domcontentloaded&customWait=2000"
            
            logger.info(f"Fetching {url} (attempt {attempt + 1}/{max_retries})...")
            response = requests.get(scrape_url, timeout=60)
            
            if response.status_code == 200:
                logger.info(f"Successfully fetched {url}")
                return response.text
            else:
                logger.warning(f"HTTP {response.status_code} for {url} (attempt {attempt + 1})")
                if attempt < max_retries - 1:
                    continue
                    
        except Exception as e:
            logger.error(f"Error fetching {url} (attempt {attempt + 1}): {e}")
            if attempt < max_retries - 1:
                continue
    
    logger.error(f"Failed to fetch {url} after {max_retries} attempts")
    return None


def scrape_listing(listing_url, existing_urls, max_retries=3):
    """
    Scrape a single listing page
    
    Args:
        listing_url: URL of the listing
        existing_urls: Set of already scraped URLs
        max_retries: Maximum retries if too many None fields
        
    Returns:
        Property data dictionary or None
    """
    try:
        # Check if URL already exists
        if listing_url in existing_urls:
            logger.info(f"Listing already exists, skipping: {listing_url}")
            return None
        
        for attempt in range(max_retries):
            logger.info(f"Scraping listing: {listing_url} (attempt {attempt + 1}/{max_retries})")
            
            # Fetch page HTML
            html = fetch_page_with_scrapedo(listing_url)
            if not html:
                if attempt < max_retries - 1:
                    logger.warning(f"Failed to fetch HTML, retrying...")
                    continue
                return None
            
            soup = BeautifulSoup(html, 'html.parser')
            
            property_data = {
                'listing_url': listing_url,
                'scraped_at': datetime.now().isoformat()
            }
            
            # Title from h1.title-announcement
            try:
                title_h1 = soup.find('h1', class_='title-announcement')
                if title_h1:
                    property_data['title'] = title_h1.get_text(strip=True)
                    logger.info(f"Title: {property_data['title']}")
                else:
                    property_data['title'] = None
            except Exception as e:
                logger.warning(f"Error extracting title: {e}")
                property_data['title'] = None
            
            # External ID from listing_url
            try:
                external_id = listing_url.replace('https://www.bazaraki.com', '').replace('http://www.bazaraki.com', '')
                property_data['external_id'] = external_id
                # logger.info(f"External ID: {external_id}")
            except Exception as e:
                logger.warning(f"Error extracting external_id: {e}")
                property_data['external_id'] = None
            
            # City and region from span[itemprop="address"]
            try:
                address_span = soup.find('span', itemprop='address')
                if address_span:
                    address_text = address_span.get_text(strip=True)
                    if ',' in address_text:
                        parts = address_text.split(',', 1)
                        property_data['city'] = parts[0].strip()
                        property_data['region'] = parts[1].strip() if len(parts) > 1 else None
                    else:
                        property_data['city'] = address_text
                        property_data['region'] = None
                    # logger.info(f"City: {property_data['city']}, Region: {property_data['region']}")
                else:
                    property_data['city'] = None
                    property_data['region'] = None
            except Exception as e:
                logger.warning(f"Error extracting city/region: {e}")
                property_data['city'] = None
                property_data['region'] = None
            
                # Currency and price from meta tags inside div.announcement-price__cost
            try:
                price_div = soup.find('div', class_='announcement-price__cost')
                
                if price_div:
                    # Currency from meta[itemprop="priceCurrency"]
                    currency_meta = price_div.find('meta', itemprop='priceCurrency')
                    if currency_meta:
                        property_data['currency'] = currency_meta.get('content')
                    else:
                        property_data['currency'] = None
                    
                    # Price from meta[itemprop="price"]
                    price_meta = price_div.find('meta', itemprop='price')
                    if price_meta:
                        property_data['price'] = price_meta.get('content')
                    else:
                        property_data['price'] = None
                else:
                    property_data['currency'] = None
                    property_data['price'] = None
                
                # logger.info(f"Currency: {property_data['currency']}, Price: {property_data['price']}")
            except Exception as e:
                logger.warning(f"Error extracting currency/price: {e}")
                property_data['currency'] = None
                property_data['price'] = None
            
            # Ref from listing_url
            try:
                ref_match = re.search(r'/adv/(\d+)_', listing_url)
                if ref_match:
                    property_data['ref'] = ref_match.group(1)
                    # logger.info(f"Ref: {property_data['ref']}")
                else:
                    property_data['ref'] = None
            except Exception as e:
                logger.warning(f"Error extracting ref: {e}")
                property_data['ref'] = None
            
                # Property type from ul.chars-column
            try:
                chars_ul = soup.find('ul', class_='chars-column')
                property_data['property_type'] = None
                
                if chars_ul:
                    lis = chars_ul.find_all('li')
                    for li in lis:
                        key_span = li.find('span', class_='key-chars')
                        if key_span:
                            key_text = key_span.get_text(strip=True)
                            
                            if 'Type:' in key_text or 'Land type:' in key_text:
                                if 'Type:' in key_text and 'Land type:' not in key_text:
                                    value_a = li.find('a', class_='value-chars')
                                    if value_a:
                                        property_data['property_type'] = value_a.get_text(strip=True)
                                else:
                                    value_span = li.find('span', class_='value-chars')
                                    if value_span:
                                        property_data['property_type'] = value_span.get_text(strip=True)
                                break
                
                # logger.info(f"Property type: {property_data['property_type']}")
            except Exception as e:
                logger.warning(f"Error extracting property_type: {e}")
                property_data['property_type'] = None
            
                # Size from ul.chars-column (Plot area or Property area)
            try:
                chars_ul = soup.find('ul', class_='chars-column')
                property_data['size'] = None
                plot_area_found = False
                
                if chars_ul:
                    lis = chars_ul.find_all('li')
                    for li in lis:
                        key_span = li.find('span', class_='key-chars')
                        if key_span:
                            key_text = key_span.get_text(strip=True)
                            
                            if 'Plot area:' in key_text:
                                value_a = li.find('a', class_='value-chars')
                                if value_a:
                                    size_text = value_a.get_text(strip=True)
                                    size_match = re.search(r'(\d+(?:\.\d+)?)', size_text)
                                    property_data['size'] = size_match.group(1) if size_match else None
                                    plot_area_found = True
                                    break
                            elif 'Property area:' in key_text and not plot_area_found:
                                value_a = li.find('a', class_='value-chars')
                                if value_a:
                                    size_text = value_a.get_text(strip=True)
                                    size_match = re.search(r'(\d+(?:\.\d+)?)', size_text)
                                    property_data['size'] = size_match.group(1) if size_match else None
                
                # logger.info(f"Size: {property_data['size']}")
            except Exception as e:
                logger.warning(f"Error extracting size: {e}")
                property_data['size'] = None
            
                # Bedrooms from ul.chars-column
            try:
                chars_ul = soup.find('ul', class_='chars-column')
                property_data['bedrooms'] = None
                
                if chars_ul:
                    lis = chars_ul.find_all('li')
                    for li in lis:
                        key_span = li.find('span', class_='key-chars')
                        if key_span:
                            key_text = key_span.get_text(strip=True)
                            
                            if 'Bedrooms:' in key_text:
                                value_a = li.find('a', class_='value-chars')
                                if value_a:
                                    bedrooms_text = value_a.get_text(strip=True)
                                    # Extract only numerical value
                                    bedrooms_match = re.search(r'(\d+)', bedrooms_text)
                                    property_data['bedrooms'] = bedrooms_match.group(1) if bedrooms_match else None
                                break
                
                # logger.info(f"Bedrooms: {property_data['bedrooms']}")
            except Exception as e:
                logger.warning(f"Error extracting bedrooms: {e}")
                property_data['bedrooms'] = None
            
                # Bathrooms from ul.chars-column
            try:
                chars_ul = soup.find('ul', class_='chars-column')
                property_data['bathrooms'] = None
                
                if chars_ul:
                    lis = chars_ul.find_all('li')
                    for li in lis:
                        key_span = li.find('span', class_='key-chars')
                        if key_span:
                            key_text = key_span.get_text(strip=True)
                            
                            if 'Bathrooms:' in key_text:
                                value_span = li.find('span', class_='value-chars')
                                if value_span:
                                    bathrooms_text = value_span.get_text(strip=True)
                                    # Extract only numerical value
                                    bathrooms_match = re.search(r'(\d+)', bathrooms_text)
                                    property_data['bathrooms'] = bathrooms_match.group(1) if bathrooms_match else None
                                break
                
                # logger.info(f"Bathrooms: {property_data['bathrooms']}")
            except Exception as e:
                logger.warning(f"Error extracting bathrooms: {e}")
                property_data['bathrooms'] = None
            
                # Property description from div.js-description p tags
            try:
                desc_div = soup.find('div', class_='js-description')
                description_parts = []
                
                if desc_div:
                    ps = desc_div.find_all('p')
                    for p in ps:
                        p_text = p.get_text(strip=True)
                        if p_text:
                            description_parts.append(p_text)
                
                property_data['property_description'] = ' '.join(description_parts) if description_parts else None
                # logger.info(f"Description length: {len(property_data['property_description']) if property_data['property_description'] else 0} characters")
            except Exception as e:
                logger.warning(f"Error extracting property description: {e}")
                property_data['property_description'] = None
            
                # Contact number from WhatsApp link
            try:
                whatsapp_link = soup.find('a', class_=re.compile(r'.*whatsapp.*js-messenger.*'))
                if whatsapp_link:
                    href = whatsapp_link.get('href', '')
                    if href and 'phone=' in href:
                        phone_match = re.search(r'phone=([^&]+)', href)
                        if phone_match:
                            property_data['contact_num'] = phone_match.group(1)
                            # logger.info(f"Contact number: {property_data['contact_num']}")
                        else:
                            property_data['contact_num'] = None
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            except Exception as e:
                logger.warning(f"Error extracting contact number: {e}")
                property_data['contact_num'] = None
        
            # Image links from img with data-src (limit to 5)
            try:
                image_links = []
                images = soup.find_all('img', class_=re.compile(r'.*announcement__images-item.*js-image-show-full.*'))
                
                for img in images[:5]:
                    src = img.get('data-src')
                    if src:
                        image_links.append(src)
                
                property_data['image_links'] = json.dumps(image_links) if image_links else json.dumps([])
                # logger.info(f"Collected {len(image_links)} images")
            except Exception as e:
                logger.warning(f"Error extracting images: {e}")
                property_data['image_links'] = json.dumps([])
            
            # Check if too many fields are None
            none_count = sum(1 for value in property_data.values() if value is None)
            if none_count > 10:
                if attempt < max_retries - 1:
                    logger.warning(f"Too many None fields ({none_count}), retrying...")
                    continue
                else:
                    logger.error(f"Still too many None fields ({none_count}) after {max_retries} attempts")
            
            logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
            return property_data
        
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


def get_next_page_url(soup, base_url='https://www.bazaraki.com'):
    """
    Get the next page URL from pagination link
    
    Args:
        soup: BeautifulSoup object of current page
        base_url: Base URL to prepend if href is relative
        
    Returns:
        Next page URL or None if not found
    """
    try:
        next_link = soup.find('a', class_='number-list-next js-page-filter number-list-line')
        if next_link:
            href = next_link.get('href')
            if href:
                if href.startswith('http'):
                    return href
                else:
                    return base_url + href
        return None
    except Exception as e:
        logger.warning(f"Error finding next page link: {e}")
        return None


def scrape_page(page_url, existing_urls):
    """
    Scrape listings from a single search results page
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        
    Returns:
        Tuple of (number of listings scraped, next page URL)
    """
    try:
        logger.info(f"Opening page: {page_url}")
        
        # Fetch page HTML
        html = fetch_page_with_scrapedo(page_url)
        if not html:
            return 0, None
        
        soup = BeautifulSoup(html, 'html.parser')
        
        # Find all listing links
        listing_links = soup.find_all('a', class_='advert__content-title')
        logger.info(f"Found {len(listing_links)} listings on {page_url}")
        
        if len(listing_links) == 0:
            logger.warning(f"No listings found on page: {page_url}")
            return 0, None
        
        # Collect all listing URLs
        listing_urls = []
        for link in listing_links:
            href = link.get('href')
            if href:
                if not href.startswith('http'):
                    full_url = 'https://www.bazaraki.com' + href
                else:
                    full_url = href
                listing_urls.append(full_url)
        
        logger.info(f"Collected {len(listing_urls)} listing URLs")
        
        # Filter out already scraped URLs to save API credits
        new_listing_urls = [url for url in listing_urls if url not in existing_urls]
        skipped_count = len(listing_urls) - len(new_listing_urls)
        
        if skipped_count > 0:
            logger.info(f"Skipping {skipped_count} already scraped listings (deduplication)")
        
        if len(new_listing_urls) == 0:
            logger.info(f"All listings on {page_url} already scraped")
            # Get next page URL even if all current listings are duplicates
            next_page_url = get_next_page_url(soup)
            return 0, next_page_url
        
        logger.info(f"Processing {len(new_listing_urls)} new listings in batches of 15")
        
        # Scrape listings in batches of 15
        scraped_count = 0
        batch_size = 15
        
        for batch_start in range(0, len(new_listing_urls), batch_size):
            batch_end = min(batch_start + batch_size, len(new_listing_urls))
            batch_urls = new_listing_urls[batch_start:batch_end]
            
            logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {len(new_listing_urls)} listings")
            
            # Process batch in parallel using ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=40) as executor:
                futures = [executor.submit(scrape_listing, url, existing_urls) for url in batch_urls]
                
                for idx, future in enumerate(futures):
                    try:
                        property_data = future.result()
                        
                        if property_data:
                            save_to_csv([property_data])
                            existing_urls.add(property_data['listing_url'])
                            scraped_count += 1
                            logger.info(f"Scraped listing {batch_start + idx + 1}/{len(new_listing_urls)}: {property_data.get('title', 'N/A')}")
                    except Exception as e:
                        logger.error(f"Error processing listing {batch_start + idx + 1}: {e}")
        
        logger.info(f"Completed {page_url}: Scraped {scraped_count}/{len(new_listing_urls)} new listings ({skipped_count} duplicates skipped)")
        
        # Get next page URL
        next_page_url = get_next_page_url(soup)
        
        return scraped_count, next_page_url
        
    except Exception as e:
        logger.error(f"Error scraping page {page_url}: {e}", exc_info=True)
        return 0, None


def worker_scrape_page(page_url, existing_urls, worker_id):
    """
    Worker function that scrapes a page
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        worker_id: ID of the worker
        
    Returns:
        Tuple of (number of listings scraped, next page URL)
    """
    scraped_count, next_page_url = scrape_page(page_url, existing_urls)
    logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings scraped")
    return scraped_count, next_page_url


def get_max_page_number(base_url):
    """
    Get the maximum page number by scraping the first page and extracting from pagination
    
    Args:
        base_url: Base URL to check
        
    Returns:
        int: Maximum page number or 100 as default
    """
    try:
        logger.info("Fetching first page to determine maximum page number...")
        first_page_url = f"{base_url}?page=1"
        html = fetch_page_with_scrapedo(first_page_url)
        
        if not html:
            logger.warning("Could not fetch first page, defaulting to 100 pages")
            return 100
        
        soup = BeautifulSoup(html, 'html.parser')
        
        # Find ul with class 'number-list'
        number_list_ul = soup.find('ul', class_='number-list')
        if not number_list_ul:
            logger.warning("Could not find pagination ul.number-list, defaulting to 100 pages")
            return 100
        
        # Get all li elements
        lis = number_list_ul.find_all('li')
        if not lis:
            logger.warning("No li elements found in pagination, defaulting to 100 pages")
            return 100
        
        # Get the last li and extract the <a> inner text
        last_li = lis[-1]
        last_a = last_li.find('a')
        
        if last_a:
            page_text = last_a.get_text(strip=True)
            # Extract number from text
            page_match = re.search(r'(\d+)', page_text)
            if page_match:
                max_page = int(page_match.group(1))
                logger.info(f"Detected maximum page number: {max_page}")
                return max_page
        
        logger.warning("Could not extract page number from last li, defaulting to 100 pages")
        return 100
        
    except Exception as e:
        logger.error(f"Error determining max page number: {e}")
        return 100


def scrape_bazaraki():
    """
    Scrape Bazaraki Cyprus properties using 4 workers scraping different pages
    Workers operate independently - as soon as one finishes, it picks up the next page
    """
    # Clear existing data files at the start
    clear_data_files()
    
    # Load existing URLs (will be empty after clearing, but used for in-session duplicate checking)
    existing_urls = load_existing_urls()
    
    # Configuration
    num_workers = 4
    base_url = BAZARAKI_URL.split('?')[0] if '?' in BAZARAKI_URL else BAZARAKI_URL
    
    # Get maximum page number from pagination
    max_page = get_max_page_number(base_url)
    
    # Start with page 149, 150, 151, 152 to utilize all workers immediately
    current_urls = [f"{base_url}?page=149", f"{base_url}?page=150", f"{base_url}?page=151", f"{base_url}?page=152"]
    
    # Track the next page to add to queue
    next_page_number = 153
    
    total_scraped = 0
    
    logger.info(f"Starting {num_workers} workers (max page: {max_page})")
    
    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        # Keep track of active futures and worker assignments
        active_futures = {}
        worker_assignments = {}  # Track which worker is handling which future
        available_workers = list(range(1, num_workers + 1))  # [1, 2, 3, 4]
        
        # Submit initial pages
        for idx, page_url in enumerate(current_urls):
            worker_id = available_workers.pop(0)
            future = executor.submit(worker_scrape_page, page_url, existing_urls, worker_id)
            active_futures[future] = page_url
            worker_assignments[future] = worker_id
        
        processed_urls = set(active_futures.values())
        
        # Process results as they complete
        while active_futures:
            # Wait for any future to complete
            for future in as_completed(active_futures):
                page_url = active_futures.pop(future)
                worker_id = worker_assignments.pop(future)
                
                try:
                    scraped_count, _ = future.result()
                    total_scraped += scraped_count
                    
                    logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings. Total: {total_scraped}")
                    
                    # Check if we have more pages to process
                    if next_page_number <= max_page:
                        next_url = f"{base_url}?page={next_page_number}"
                        
                        # Skip if already processed
                        if next_url not in processed_urls:
                            processed_urls.add(next_url)
                            new_future = executor.submit(worker_scrape_page, next_url, existing_urls, worker_id)
                            active_futures[new_future] = next_url
                            worker_assignments[new_future] = worker_id
                            logger.info(f"Worker {worker_id} starting {next_url} (Page {next_page_number}/{max_page}, Active workers: {len(active_futures)})")
                            next_page_number += 1
                        else:
                            available_workers.append(worker_id)
                            logger.info(f"Worker {worker_id} idle - page already processed. Active workers: {len(active_futures)}")
                    else:
                        available_workers.append(worker_id)
                        logger.info(f"Worker {worker_id} finished - no more pages. Active workers: {len(active_futures)}")
                    
                except Exception as e:
                    logger.error(f"Worker {worker_id} error processing {page_url}: {e}")
                    available_workers.append(worker_id)
                
                break  # Exit for loop after processing one completed future
    
    logger.info(f"Scraping completed! Total properties scraped: {total_scraped}")


if __name__ == "__main__":
    scrape_bazaraki()
