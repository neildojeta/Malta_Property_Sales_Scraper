"""
RE/MAX Malta scraper using scrape.do API
"""
import sys
import asyncio
import csv
import json
import re
import aiohttp
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, quote_plus
from bs4 import BeautifulSoup

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import REMAX_URL, SCRAPE_API_KEY
from scripts.p_logging import get_logger

logger = get_logger('remax_malta_scrapedo')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)

# Scrape.do API endpoint
SCRAPEDO_API = "https://api.scrape.do"


async def fetch_with_scrapedo(session, url):
    """
    Fetch a URL using scrape.do API
    
    Args:
        session: aiohttp ClientSession
        url: URL to fetch
    
    Returns:
        HTML content as string or None if error
    """
    try:
        # Build scrape.do API URL with proper URL encoding
        api_url = f"{SCRAPEDO_API}?token={SCRAPE_API_KEY}&url={quote_plus(url)}&render=true"
        
        async with session.get(api_url, timeout=120) as response:
            if response.status == 200:
                return await response.text()
            else:
                logger.error(f"Scrape.do API returned status {response.status} for {url}")
                return None
                
    except asyncio.TimeoutError:
        logger.error(f"Timeout fetching {url} with scrape.do")
        return None
    except Exception as e:
        logger.error(f"Error fetching {url} with scrape.do: {e}")
        return None


async def scrape_single_listing(session, listing_url):
    """
    Scrape a single property listing from RE/MAX Malta
    
    Args:
        session: aiohttp ClientSession
        listing_url: URL of the listing to scrape
    
    Returns:
        Property data dictionary or None if error
    """
    try:
        logger.info(f"Processing listing: {listing_url}")
        
        # Fetch page HTML
        html = await fetch_with_scrapedo(session, listing_url)
        if not html:
            return None
        
        soup = BeautifulSoup(html, 'html.parser')
        
        # Initialize property data
        property_data = {
            'listing_url': listing_url,
            'scraped_at': datetime.now().isoformat(),
            'currency': 'EUR'
        }
        
        # Title and location from h1 in main-description--title
        try:
            title_container = soup.select_one('div.main-description--title h1')
            if title_container:
                full_title = title_container.get_text(strip=True)
                property_data['title'] = full_title
                logger.info(f"Title: {full_title}")
                
                # Extract location (after "in")
                if ' in ' in full_title:
                    parts = full_title.split(' in ', 1)
                    location = parts[1].strip()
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
            property_type_input = soup.select_one('input[type="hidden"][name="property-type"]')
            if property_type_input:
                property_data['property_type'] = property_type_input.get('value', '').strip() or None
            else:
                property_data['property_type'] = None
        except Exception as e:
            logger.warning(f"Could not extract property_type: {e}")
            property_data['property_type'] = None
        
        # Price from p inside price-with-exchange--price
        try:
            price_container = soup.select_one('div.price-with-exchange--price p')
            if price_container:
                price_text = price_container.get_text(strip=True)
                # Clean price (remove currency symbols, commas)
                price_clean = re.sub(r'[€$£,]', '', price_text).strip()
                property_data['price'] = price_clean
            else:
                property_data['price'] = None
        except Exception as e:
            logger.warning(f"Could not extract price: {e}")
            property_data['price'] = None
        
        # Ref from span.leading-none in first main-description--location
        try:
            location_container = soup.select_one('div.main-description--location')
            if location_container:
                ref_span = location_container.select_one('span.leading-none')
                if ref_span:
                    ref_text = ref_span.get_text(strip=True)
                    # Extract just the ID part from "REF-ID: 240231092-48" -> "240231092-48"
                    if 'REF-ID:' in ref_text:
                        ref_clean = ref_text.replace('REF-ID:', '').strip()
                    else:
                        ref_clean = ref_text
                    
                    property_data['ref'] = ref_clean
                    property_data['external_id'] = ref_clean
                else:
                    property_data['ref'] = None
                    property_data['external_id'] = None
            else:
                property_data['ref'] = None
                property_data['external_id'] = None
        except Exception as e:
            logger.warning(f"Could not extract ref: {e}")
            property_data['ref'] = None
            property_data['external_id'] = None
        
        # Bedrooms and bathrooms from overview-stats div
        try:
            stats_container = soup.select('div.overview-stats p')
            
            if len(stats_container) >= 1:
                bedrooms_text = stats_container[0].get_text(strip=True)
                bedroom_match = re.search(r'(\d+)', bedrooms_text)
                property_data['bedrooms'] = bedroom_match.group(1) if bedroom_match else None
            else:
                property_data['bedrooms'] = None
            
            if len(stats_container) >= 2:
                bathrooms_text = stats_container[1].get_text(strip=True)
                bathroom_match = re.search(r'(\d+)', bathrooms_text)
                property_data['bathrooms'] = bathroom_match.group(1) if bathroom_match else None
            else:
                property_data['bathrooms'] = None
        except Exception as e:
            logger.warning(f"Could not extract bedrooms/bathrooms: {e}")
            property_data['bedrooms'] = None
            property_data['bathrooms'] = None
        
        # Plot size, internal area, external area from overview section
        try:
            overview_container = soup.select('div.main-description--overview.scroll-margin-top--header div.row div.col-md-4')
            
            # Initialize area fields
            property_data['plot_size'] = None
            property_data['internal_area'] = None  
            property_data['external_area'] = None
            
            # Extract numerical values from col-md-4 elements
            area_texts = []
            for i in range(min(len(overview_container), 3)):
                try:
                    area_text = overview_container[i].get_text(strip=True)
                    # Extract only numbers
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
        except Exception as e:
            logger.warning(f"Could not extract area information: {e}")
            property_data['plot_size'] = None
            property_data['internal_area'] = None
            property_data['external_area'] = None
        
        # Property description from main-description--description
        try:
            desc_container = soup.select_one('div.main-description--description div')
            if desc_container:
                property_data['property_description'] = desc_container.get_text(strip=True)
            else:
                property_data['property_description'] = None
        except Exception as e:
            logger.warning(f"Could not extract property description: {e}")
            property_data['property_description'] = None
        
        # Image links from style attribute of div elements in carousel-cell carousel-cell--image
        try:
            image_links = []
            image_containers = soup.select('div.carousel-cell.carousel-cell--image div')
            
            for container in image_containers:
                try:
                    style_attr = container.get('style', '')
                    if 'jade.uptech.mt' in style_attr:
                        start_idx = style_attr.find('https://jade.uptech.mt')
                        if start_idx != -1:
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
                except Exception as e:
                    logger.warning(f"Error extracting image: {e}")
            
            # Remove duplicates and store as JSON (limit to 10 images)
            unique_images = list(set(image_links))[:10]
            property_data['image_links'] = json.dumps(unique_images) if unique_images else json.dumps([])
        except Exception as e:
            logger.warning(f"Could not extract images: {e}")
            property_data['image_links'] = json.dumps([])
        
        # Contact number from first <a> element inside div class "mt-20 pl-20"
        try:
            contact_container = soup.select('div.mt-20.pl-20 p a')
            if contact_container:
                contact_text = contact_container[0].get_text(strip=True)
                property_data['contact_num'] = contact_text if contact_text else None
            else:
                property_data['contact_num'] = None
        except Exception as e:
            logger.warning(f"Could not extract contact number: {e}")
            property_data['contact_num'] = None
        
        logger.info(f"Successfully scraped listing: {property_data.get('title', 'N/A')}")
        return property_data
        
    except Exception as e:
        logger.error(f"Error scraping listing {listing_url}: {e}", exc_info=True)
        return None


async def scrape_page_worker(worker_id, page_queue, all_properties_data):
    """
    Worker function that processes pages from a shared queue using scrape.do
    
    Args:
        worker_id: Unique identifier for this worker
        page_queue: asyncio.Queue containing page numbers to process
        all_properties_data: Shared list to store results
    """
    async with aiohttp.ClientSession() as session:
        try:
            while True:
                try:
                    # Get next page number from queue
                    page_num = await asyncio.wait_for(page_queue.get(), timeout=10.0)
                    if page_num is None:  # Shutdown signal
                        break
                    
                    logger.info(f"Worker {worker_id}: Processing page {page_num}")
                    
                    # Build page URL - remove any existing page parameter first
                    base_url = REMAX_URL.split('&page=')[0].split('?page=')[0]
                    page_url = f"{base_url}&page={page_num}"
                    
                    # Fetch page HTML
                    html = await fetch_with_scrapedo(session, page_url)
                    if not html:
                        logger.warning(f"Worker {worker_id}: Could not fetch page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    soup = BeautifulSoup(html, 'html.parser')
                    
                    # Find all property card information elements
                    property_elements = soup.select('div.property-card--information')
                    
                    if not property_elements:
                        logger.warning(f"Worker {worker_id}: No property elements found on page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    logger.info(f"Worker {worker_id}: Found {len(property_elements)} properties on page {page_num}")
                    
                    # Get all listing URLs
                    listing_urls = []
                    for element in property_elements:
                        try:
                            link = element.select_one('a[href]')
                            if link:
                                href = link.get('href', '')
                                if href:
                                    full_url = urljoin('https://remax-malta.com/', href)
                                    listing_urls.append(full_url)
                        except Exception as e:
                            logger.warning(f"Worker {worker_id}: Could not get href: {e}")
                    
                    logger.info(f"Worker {worker_id}: Collected {len(listing_urls)} listing URLs from page {page_num}")
                    
                    if not listing_urls:
                        logger.warning(f"Worker {worker_id}: No listing URLs found on page {page_num}")
                        page_queue.task_done()
                        continue
                    
                    # Scrape all listings from current page (limit to 5 for testing)
                    for i, listing_url in enumerate(listing_urls):
                        logger.info(f"Worker {worker_id}: Processing listing {i+1}/{len(listing_urls)} on page {page_num}")
                        
                        property_data = await scrape_single_listing(session, listing_url)
                        
                        if property_data:
                            all_properties_data.append(property_data)
                            # Save individual property
                            save_to_csv([property_data])
                            save_to_json([property_data])
                        
                        # Small delay between listings
                        await asyncio.sleep(1)
                    
                    logger.info(f"Worker {worker_id}: Completed page {page_num}")
                    page_queue.task_done()
                    
                    # Random delay before processing next page
                    await asyncio.sleep(2)
                    
                except asyncio.TimeoutError:
                    # No more pages in queue, worker can exit
                    logger.info(f"Worker {worker_id}: No more pages to process, shutting down")
                    break
                except Exception as e:
                    logger.error(f"Worker {worker_id}: Error processing page: {e}")
                    page_queue.task_done()
                    continue
                    
        except Exception as e:
            logger.error(f"Worker {worker_id}: Fatal error: {e}")


async def scrape_remax_malta():
    """
    Scrape RE/MAX Malta properties using scrape.do API with multiple workers
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    try:
        # First, fetch the first page to determine max_pages
        logger.info("Fetching first page to determine total number of pages...")
        async with aiohttp.ClientSession() as temp_session:
            html = await fetch_with_scrapedo(temp_session, REMAX_URL)
            if html:
                soup = BeautifulSoup(html, 'html.parser')
                pagination_buttons = soup.select('div.pagination--button')
                
                # Get the second to last pagination button
                if len(pagination_buttons) >= 2:
                    second_last_button = pagination_buttons[-2]
                    p_element = second_last_button.select_one('p')
                    if p_element:
                        max_pages_text = p_element.get_text(strip=True)
                        try:
                            max_pages = int(max_pages_text)
                            logger.info(f"Detected max_pages: {max_pages}")
                        except ValueError:
                            logger.warning(f"Could not parse max_pages from '{max_pages_text}', defaulting to 50")
                            max_pages = 50
                    else:
                        logger.warning("No <p> element found in second-to-last pagination button, defaulting to 50")
                        max_pages = 50
                else:
                    logger.warning(f"Only {len(pagination_buttons)} pagination buttons found, defaulting to 50")
                    max_pages = 50
            else:
                logger.warning("Could not fetch first page, defaulting to max_pages=50")
                max_pages = 50
        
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
                scrape_page_worker(worker_id + 1, page_queue, all_properties_data)
            )
            workers.append(worker)
        
        logger.info(f"Started {num_workers} workers to process pages with scrape.do (max_pages: {max_pages})")
        
        # Monitor workers and add more pages if needed
        page_counter = initial_page_count
        monitoring_active = True
        
        while monitoring_active:
            # Check if queue is getting empty and workers are still running
            queue_size = page_queue.qsize()
            active_workers = sum(1 for w in workers if not w.done())
            
            if queue_size < 5 and active_workers > 0 and page_counter < max_pages:
                # Add more pages to queue (smaller batches)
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
        
        logger.info(f"Scraping completed with scrape.do! Total properties scraped: {len(all_properties_data)}")
        
    except Exception as e:
        logger.error(f"Error during RE/MAX Malta scraping: {e}", exc_info=True)
        raise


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


if __name__ == "__main__":
    asyncio.run(scrape_remax_malta())
