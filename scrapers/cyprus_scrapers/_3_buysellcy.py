"""
BuySellCy Cyprus scraper using Scrape.do API mode
# 4 Workers processing different pages in parallel
# Handles cookie modal with browser actions
"""
import sys
import requests
import urllib.parse
import json
import csv
import re
from pathlib import Path
from bs4 import BeautifulSoup
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent.parent))

from src.config import BUYSELLCY_URL, SCRAPE_API_KEY
from scripts.p_logging import get_logger

logger = get_logger('buysellcy')

# Create data directory
DATA_DIR = Path(__file__).parent.parent.parent / 'data' / 'cyprus_data'
DATA_DIR.mkdir(exist_ok=True, parents=True)

# Thread lock for CSV file operations
csv_lock = threading.Lock()


def clear_data_files():
    """Clear existing CSV file at the start of a new run"""
    csv_file = DATA_DIR / 'buysellcy_listings.csv'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")


def load_existing_urls():
    """Load existing listing URLs from CSV file for deduplication during the run"""
    csv_file = DATA_DIR / 'buysellcy_listings.csv'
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


def fetch_page(url, max_retries=3):
    """Fetch a page using Scrape.do API without browser actions"""
    for attempt in range(max_retries):
        try:
            encoded_url = urllib.parse.quote(url)
            api_url = (
                f"http://api.scrape.do/"
                f"?url={encoded_url}"
                f"&token={SCRAPE_API_KEY}"
                f"&render=true"
                f"&waitUntil=domcontentloaded"
                f"&customWait=2000"
            )
            
            logger.info(f"Fetching {url} (attempt {attempt + 1}/{max_retries})...")
            response = requests.get(api_url, timeout=120)
            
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


def save_to_csv(data, filename='buysellcy_listings.csv'):
    """Save property data to CSV file"""
    if not data:
        logger.warning("No data to save to CSV")
        return
    
    filepath = DATA_DIR / filename
    
    with csv_lock:
        file_exists = filepath.exists()
        
        fieldnames = [
            'listing_url', 'external_id', 'ref', 'title', 'property_type', 'location',
            'price', 'currency', 'size', 'bedrooms', 'bathrooms',
            'property_description', 'contact_num', 'image_links', 'scraped_at'
        ]
        
        if file_exists:
            with open(filepath, 'a', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                writer.writerow(data)
        else:
            with open(filepath, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                writer.writeheader()
                writer.writerow(data)
    
    logger.info(f"Saved listing to {filepath}")


def scrape_listing(listing_url, existing_urls):
    """Scrape a single listing page"""
    try:
        # Check if URL already exists
        if listing_url in existing_urls:
            logger.info(f"Listing already exists, skipping: {listing_url}")
            return None
        
        logger.info(f"Scraping listing: {listing_url}")
        
        html = fetch_page(listing_url)
        if not html:
            return None
        
        soup = BeautifulSoup(html, 'html.parser')
        
        property_data = {
            'listing_url': listing_url,
            'scraped_at': datetime.now().isoformat()
        }
        
        # Extract ref and external_id from listing_url
        # "https://www.buysellcyprus.com/property-for-sale/famagusta/deryneia/2-bed-apartment-for-sale-deryneia-famagusta-7947897.html"
        try:
            url_parts = listing_url.rstrip('.html').split('/')
            last_part = url_parts[-1]  # "2-bed-apartment-for-sale-deryneia-famagusta-7947897"
            ref_match = re.search(r'-(\d+)$', last_part)
            if ref_match:
                property_data['ref'] = ref_match.group(1)
            else:
                property_data['ref'] = None
            property_data['external_id'] = last_part
        except Exception as e:
            logger.warning(f"Error extracting ref/external_id: {e}")
            property_data['ref'] = None
            property_data['external_id'] = None
        
        # Title from <b> inside div.bs-listing-info-header
        try:
            header_div = soup.find('div', class_='bs-listing-info-header')
            if header_div:
                title_b = header_div.find('b')
                if title_b:
                    property_data['title'] = title_b.get_text(strip=True)
                else:
                    property_data['title'] = None
            else:
                property_data['title'] = None
        except Exception as e:
            logger.warning(f"Error extracting title: {e}")
            property_data['title'] = None
        
        # Property type from title
        # "4 Bedroom Detached house" -> "Detached house"
        try:
            if property_data['title']:
                title_parts = property_data['title'].split(' ', 2)
                if len(title_parts) >= 3:
                    property_data['property_type'] = ' '.join(title_parts[2:])
                else:
                    property_data['property_type'] = property_data['title']
            else:
                property_data['property_type'] = None
        except Exception as e:
            logger.warning(f"Error extracting property_type: {e}")
            property_data['property_type'] = None
        
        # Location from h2.carousel-wrapper-heading inside div.related-listings
        # "Properties around Deryneia, Famagusta" -> "Deryneia, Famagusta"
        try:
            related_div = soup.find('div', class_='related-listings')
            if related_div:
                heading_h2 = related_div.find('h2', class_='carousel-wrapper-heading')
                if heading_h2:
                    heading_text = heading_h2.get_text(strip=True)
                    # Remove "Properties around " prefix
                    property_data['location'] = heading_text.replace('Properties around ', '')
                else:
                    property_data['location'] = None
            else:
                property_data['location'] = None
        except Exception as e:
            logger.warning(f"Error extracting location: {e}")
            property_data['location'] = None
        
        # Currency and price from span.bs-listing-info-price-base
        # "€170,000 " -> currency: EUR, price: 170000
        try:
            price_span = soup.find('span', class_='bs-listing-info-price-base')
            if price_span:
                price_text = price_span.get_text(strip=True)
                # Extract currency symbol
                if '€' in price_text:
                    property_data['currency'] = 'EUR'
                elif '$' in price_text:
                    property_data['currency'] = 'USD'
                elif '£' in price_text:
                    property_data['currency'] = 'GBP'
                else:
                    property_data['currency'] = None
                
                # Extract numeric value
                price_match = re.search(r'[\d,]+', price_text)
                if price_match:
                    property_data['price'] = price_match.group(0).replace(',', '')
                else:
                    property_data['price'] = None
            else:
                property_data['currency'] = None
                property_data['price'] = None
        except Exception as e:
            logger.warning(f"Error extracting currency/price: {e}")
            property_data['currency'] = None
            property_data['price'] = None
        
        # Bedrooms, bathrooms, and size from ul#multi-column
        try:
            multi_column_ul = soup.find('ul', id='multi-column')
            property_data['bedrooms'] = None
            property_data['bathrooms'] = None
            property_data['size'] = None
            
            if multi_column_ul:
                lis = multi_column_ul.find_all('li')
                for li in lis:
                    span = li.find('span')
                    if span:
                        span_text = span.get_text(strip=True)
                        
                        if 'Bedrooms' in span_text:
                            bed_match = re.search(r'(\d+)', span_text)
                            if bed_match:
                                property_data['bedrooms'] = bed_match.group(1)
                        
                        elif 'Bathrooms' in span_text:
                            bath_match = re.search(r'(\d+)', span_text)
                            if bath_match:
                                property_data['bathrooms'] = bath_match.group(1)
                        
                        elif 'Total covered area' in span_text:
                            size_match = re.search(r'(\d+)', span_text)
                            if size_match:
                                property_data['size'] = size_match.group(1)
        except Exception as e:
            logger.warning(f"Error extracting bedrooms/bathrooms/size: {e}")
        
        # Contact number
        # Location "Deryneia, Famagusta" -> search for "Famagusta:" in footer
        try:
            if property_data['location']:
                location_parts = property_data['location'].split(',')
                if len(location_parts) >= 2:
                    search_term = location_parts[-1].strip() + ':'
                    
                    footer_div = soup.find('div', class_='footer-main-area')
                    if footer_div:
                        footer_divs = footer_div.find_all('div')
                        for div in footer_divs:
                            div_text = div.get_text(strip=True)
                            if search_term in div_text:
                                # "<div><b>Paphos:</b> +357 26204404</div>" -> "+35726204404"
                                phone_match = re.search(r'\+\d+\s*[\d\s]+', div_text)
                                if phone_match:
                                    property_data['contact_num'] = phone_match.group(0).replace(' ', '')
                                    break
                        else:
                            property_data['contact_num'] = None
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            else:
                property_data['contact_num'] = None
        except Exception as e:
            logger.warning(f"Error extracting contact_num: {e}")
            property_data['contact_num'] = None
        
        # Property description from p.description-text
        try:
            desc_p = soup.find('p', class_='description-text')
            if desc_p:
                property_data['property_description'] = desc_p.get_text(strip=True)
            else:
                property_data['property_description'] = None
        except Exception as e:
            logger.warning(f"Error extracting property_description: {e}")
            property_data['property_description'] = None
        
        # Image links from span.bs-thumbnail.bs-thumbnail-static (limit 5)
        try:
            image_links = []
            thumbnail_spans = soup.find_all('span', class_='bs-thumbnail bs-thumbnail-static')
            
            for span in thumbnail_spans[:5]:
                img = span.find('img')
                if img and img.get('src'):
                    image_links.append(img['src'])
            
            property_data['image_links'] = json.dumps(image_links) if image_links else json.dumps([])
        except Exception as e:
            logger.warning(f"Error extracting image_links: {e}")
            property_data['image_links'] = json.dumps([])
        
        logger.info(f"Successfully scraped: {property_data.get('title', 'N/A')}")
        return property_data
        
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


def scrape_page(page_url, existing_urls):
    """
    Scrape listings from a single search results page
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        
    Returns:
        Number of listings scraped
    """
    try:
        logger.info(f"Opening page: {page_url}")
        
        # Fetch page HTML
        html = fetch_page(page_url)
        if not html:
            return 0
        
        soup = BeautifulSoup(html, 'html.parser')
        
        # Find all listing links from h2.listing_title_search_results
        listing_titles = soup.find_all('h2', class_='listing_title_search_results')
        logger.info(f"Found {len(listing_titles)} listings on {page_url}")
        
        if len(listing_titles) == 0:
            logger.warning(f"No listings found on page: {page_url}")
            return 0
        
        # Collect all listing URLs
        listing_urls = []
        for h2 in listing_titles:
            a_tag = h2.find('a')
            if a_tag and a_tag.get('href'):
                href = a_tag['href']
                if not href.startswith('http'):
                    full_url = 'https://www.buysellcyprus.com' + href
                else:
                    full_url = href
                listing_urls.append(full_url)
        
        logger.info(f"Collected {len(listing_urls)} listing URLs")
        
        # Filter out already scraped URLs
        new_listing_urls = [url for url in listing_urls if url not in existing_urls]
        skipped_count = len(listing_urls) - len(new_listing_urls)
        
        if skipped_count > 0:
            logger.info(f"Skipping {skipped_count} already scraped listings (deduplication)")
        
        if len(new_listing_urls) == 0:
            logger.info(f"All listings on {page_url} already scraped")
            return 0
        
        logger.info(f"Processing {len(new_listing_urls)} new listings in batches of 24")
        
        # Scrape listings in batches of 24
        scraped_count = 0
        batch_size = 24
        
        for batch_start in range(0, len(new_listing_urls), batch_size):
            batch_end = min(batch_start + batch_size, len(new_listing_urls))
            batch_urls = new_listing_urls[batch_start:batch_end]
            
            logger.info(f"Processing batch {batch_start + 1}-{batch_end} of {len(new_listing_urls)} listings")
            
            # Process batch in parallel using ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=24) as executor:
                futures = [executor.submit(scrape_listing, url, existing_urls) for url in batch_urls]
                
                for idx, future in enumerate(futures):
                    try:
                        property_data = future.result()
                        
                        if property_data:
                            save_to_csv(property_data)
                            existing_urls.add(property_data['listing_url'])
                            scraped_count += 1
                            logger.info(f"Scraped listing {batch_start + idx + 1}/{len(new_listing_urls)}: {property_data.get('title', 'N/A')}")
                    except Exception as e:
                        logger.error(f"Error processing listing {batch_start + idx + 1}: {e}")
        
        logger.info(f"Completed {page_url}: Scraped {scraped_count}/{len(new_listing_urls)} new listings ({skipped_count} duplicates skipped)")
        
        return scraped_count
        
    except Exception as e:
        logger.error(f"Error scraping page {page_url}: {e}", exc_info=True)
        return 0


def worker_scrape_page(page_url, existing_urls, worker_id):
    """
    Worker function that scrapes a page
    
    Args:
        page_url: URL of the search results page
        existing_urls: Set of already scraped URLs
        worker_id: ID of the worker
        
    Returns:
        Number of listings scraped
    """
    scraped_count = scrape_page(page_url, existing_urls)
    logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings scraped")
    return scraped_count


def scrape_buysellcy():
    """
    Scrape BuySellCy Cyprus properties using 3 workers scraping different pages
    Workers operate independently - as soon as one finishes, it picks up the next page
    """
    # Clear existing data files at the start
    clear_data_files()
    
    # Load existing URLs (will be empty after clearing, but used for in-session duplicate checking)
    existing_urls = load_existing_urls()
    
    # Configuration
    num_workers = 3
    max_page = 1000
    base_url = BUYSELLCY_URL.split('?')[0] if '?' in BUYSELLCY_URL else BUYSELLCY_URL
    
    try:
        logger.info(f"Fetching {BUYSELLCY_URL} with Scrape.do API mode")
        
        # Browser actions to handle the modal - using correct Scrape.do action format
        actions = [
            {"Action": "Wait", "Timeout": 2000},
            {"Action": "ScrollY", "Value": 100},
            {"Action": "Wait", "Timeout": 2000},
            {"Action": "Fill", "Selector": "input#cookie-email", "Value": "neilandrewsd@gmail.com"},
            {"Action": "Wait", "Timeout": 1000},
            {"Action": "Click", "Selector": "button#btn-cg-form"},
            {"Action": "WaitForRequestCompletion", "UrlPattern": "*buysellcyprus.com*", "Timeout": 10000},
        ]
        
        # Encode actions and URL for API
        json_actions = json.dumps(actions)
        encoded_actions = urllib.parse.quote(json_actions)
        encoded_url = urllib.parse.quote(BUYSELLCY_URL)
        
        # Build API URL with all parameters
        api_url = (
            f"http://api.scrape.do/"
            f"?url={encoded_url}"
            f"&token={SCRAPE_API_KEY}"
            f"&render=true"
            f"&waitUntil=domcontentloaded"
            f"&customWait=5000"
            f"&playWithBrowser={encoded_actions}"
        )
        
        logger.info("Sending request to Scrape.do API with browser actions...")
        
        # Retry logic for initial modal-handling request
        max_retries = 3
        response = None
        
        for attempt in range(max_retries):
            try:
                logger.info(f"Attempt {attempt + 1}/{max_retries} to fetch page with modal handling...")
                response = requests.get(api_url, timeout=120)
                
                if response.status_code == 200:
                    logger.info("Successfully fetched page after handling modal")
                    logger.info(f"Response length: {len(response.text)} characters")
                    break
                else:
                    logger.warning(f"HTTP {response.status_code} (attempt {attempt + 1})")
                    if attempt < max_retries - 1:
                        continue
                    else:
                        logger.error(f"Failed after {max_retries} attempts: HTTP {response.status_code}")
                        logger.error(f"Response: {response.text}")
                        return None
            except Exception as e:
                logger.error(f"Error on attempt {attempt + 1}: {e}")
                if attempt < max_retries - 1:
                    continue
                else:
                    logger.error(f"Failed after {max_retries} attempts")
                    return None
        
        if response and response.status_code == 200:
            
            # Start with pages 1-3 to utilize all workers immediately
            # Build page URLs by replacing page number in path
            current_urls = []
            for i in range(1, 4):
                # Replace page-X or page=X in the URL path
                if '/page-' in BUYSELLCY_URL:
                    page_url = re.sub(r'/page-\d+', f'/page-{i}', BUYSELLCY_URL)
                elif '/page=' in BUYSELLCY_URL:
                    page_url = re.sub(r'/page=\d+', f'/page={i}', BUYSELLCY_URL)
                else:
                    # Default: append /page-X to the URL
                    page_url = BUYSELLCY_URL.rstrip('/') + f'/page-{i}'
                current_urls.append(page_url)
            
            # Track the next page to add to queue
            next_page_number = 4
            total_scraped = 0
            
            logger.info(f"Starting {num_workers} workers (max page: {max_page})")
            
            with ThreadPoolExecutor(max_workers=num_workers) as executor:
                # Keep track of active futures and worker assignments
                active_futures = {}
                worker_assignments = {}
                available_workers = list(range(1, num_workers + 1))
                
                # Submit initial pages
                for idx, page_url in enumerate(current_urls):
                    worker_id = available_workers.pop(0)
                    future = executor.submit(worker_scrape_page, page_url, existing_urls, worker_id)
                    active_futures[future] = page_url
                    worker_assignments[future] = worker_id
                
                processed_urls = set(active_futures.values())
                
                # Process results as they complete
                while active_futures:
                    for future in as_completed(active_futures):
                        page_url = active_futures.pop(future)
                        worker_id = worker_assignments.pop(future)
                        
                        try:
                            scraped_count = future.result()
                            total_scraped += scraped_count
                            
                            logger.info(f"Worker {worker_id} completed {page_url}: {scraped_count} listings. Total: {total_scraped}")
                            
                            # Check if we have more pages to process
                            if next_page_number <= max_page:
                                # Build next page URL by replacing page number
                                if '/page-' in BUYSELLCY_URL:
                                    next_url = re.sub(r'/page-\d+', f'/page-{next_page_number}', BUYSELLCY_URL)
                                elif '/page=' in BUYSELLCY_URL:
                                    next_url = re.sub(r'/page=\d+', f'/page={next_page_number}', BUYSELLCY_URL)
                                else:
                                    next_url = BUYSELLCY_URL.rstrip('/') + f'/page-{next_page_number}'
                                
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
                        
                        break
            
            logger.info(f"Scraping completed! Total properties scraped: {total_scraped}")
        else:
            logger.error("Modal handling request failed after retries")
            
    except requests.exceptions.RequestException as e:
        logger.error(f"Request Error: {e}")
        return None
    except Exception as e:
        logger.error(f"Error during scraping: {e}", exc_info=True)
        return None


if __name__ == "__main__":
    scrape_buysellcy()
