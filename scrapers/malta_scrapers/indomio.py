"""
Indomio Malta scraper using Playwright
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

from src.config import INDOMIO_URL, TWOCAPTCHA_API_KEY
from scripts.p_logging import get_logger
from playwright.async_api import async_playwright
from twocaptcha import TwoCaptcha

logger = get_logger('indomio')

# Create data directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


async def solve_hcaptcha(page, sitekey):
    """
    Solve hCaptcha using 2Captcha service
    
    Args:
        page: Playwright page object
        sitekey: hCaptcha site key
        
    Returns:
        True if solved successfully, False otherwise
    """
    try:
        if not TWOCAPTCHA_API_KEY:
            logger.error("TWOCAPTCHA_API_KEY not configured")
            return False
        
        from twocaptcha import TwoCaptcha
        
        solver = TwoCaptcha(TWOCAPTCHA_API_KEY)
        current_url = page.url
        
        logger.info(f"Solving hCaptcha for {current_url} with sitekey: {sitekey}")
        
        try:
            result = solver.hcaptcha(
                sitekey=sitekey,
                url=current_url
            )
            
            captcha_token = result['code']
            logger.info("hCaptcha solved successfully")
            
            # Inject the token into the page
            await page.evaluate(f'''
                const textarea = document.querySelector('[name="h-captcha-response"]');
                if (textarea) {{
                    textarea.value = '{captcha_token}';
                    textarea.innerHTML = '{captcha_token}';
                }}
                const textareaG = document.querySelector('[name="g-recaptcha-response"]');
                if (textareaG) {{
                    textareaG.value = '{captcha_token}';
                    textareaG.innerHTML = '{captcha_token}';
                }}
            ''')
            
            # Trigger hCaptcha callback - check for data-callback attribute
            await page.evaluate(f'''
                const hcaptchaDiv = document.querySelector('.h-captcha');
                if (hcaptchaDiv) {{
                    const callbackName = hcaptchaDiv.getAttribute('data-callback');
                    if (callbackName && typeof window[callbackName] === 'function') {{
                        window[callbackName]('{captcha_token}');
                    }}
                }}
                
                // Also try the hcaptcha API method
                if (typeof hcaptcha !== 'undefined') {{
                    if (hcaptcha.getRespKey) {{
                        const widgetID = Object.keys(hcaptcha.getState()).filter(id => id !== 'CHECK')[0];
                        if (widgetID && hcaptcha.getState()[widgetID]) {{
                            const callback = hcaptcha.getState()[widgetID].callback;
                            if (callback) {{
                                callback('{captcha_token}');
                            }}
                        }}
                    }}
                }}
            ''')
            
            await asyncio.sleep(3)
            return True
            
        except Exception as e:
            logger.error(f"Error solving hCaptcha: {e}")
            return False
            
    except Exception as e:
        logger.error(f"Error in solve_hcaptcha: {e}")
        return False


async def check_and_solve_captcha(page):
    """
    Check if hCaptcha is present and solve it
    
    Args:
        page: Playwright page object
        
    Returns:
        True if no captcha or solved successfully, False if captcha present but not solved
    """
    try:
        # Wait a moment for page to fully load
        await asyncio.sleep(2)
        
        # Hardcoded hCaptcha sitekey for Indomio
        sitekey = "4a23e8c5-05f9-459a-83ca-4a4041cf6bea"
        
        # Check if hCaptcha div is present
        hcaptcha_div = page.locator('.h-captcha')
        if await hcaptcha_div.count() > 0:
            logger.info("hCaptcha detected")
            return await solve_hcaptcha(page, sitekey)
        
        # Check if there's bot detection text on page
        page_content = await page.content()
        if 'think you were a bot' in page_content.lower() or 'captcha' in page_content.lower():
            logger.warning("Bot detection text found - attempting to solve hCaptcha")
            await asyncio.sleep(3)
            return await solve_hcaptcha(page, sitekey)
        
        # No captcha detected
        logger.info("No CAPTCHA detected")
        return True
        
    except Exception as e:
        logger.error(f"Error checking for captcha: {e}")
        return True  # Assume no captcha on error


async def scrape_single_listing(context, listing_url, location):
    """
    Scrape a single property listing from Indomio
    
    Args:
        context: Browser context to open new tabs
        listing_url: URL of the listing to scrape
        location: Location string extracted from the location page
    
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
                    if attempt > 0:
                        await asyncio.sleep(delay)
                    
                    response = await new_page.goto(listing_url, timeout=60000)
                    await new_page.wait_for_load_state('domcontentloaded')
                    await new_page.wait_for_timeout(1000)
                    
                    if response and response.status >= 400:
                        logger.warning(f"HTTP {response.status} for {listing_url} (attempt {attempt + 1})")
                        if attempt < max_retries - 1:
                            continue
                        else:
                            logger.error(f"Persistent HTTP error {response.status} for {listing_url}")
                            return None
                    
                    await new_page.wait_for_load_state('domcontentloaded')
                    await new_page.wait_for_timeout(random.randint(1500, 3000))
                    break
                    
                except Exception as e:
                    if attempt < max_retries - 1:
                        logger.warning(f"Attempt {attempt + 1} failed for {listing_url}: {e}. Retrying...")
                        await asyncio.sleep(2 * (attempt + 1))
                    else:
                        logger.error(f"All {max_retries} attempts failed for {listing_url}: {e}")
                        raise
            
            # Initialize property data
            property_data = {
                'listing_url': listing_url,
                'location': location,
                'scraped_at': datetime.now().isoformat(),
                'currency': 'EUR'
            }
            
            # Extract ref and external_id from listing_url
            try:
                # URL format: "https://www.indomio.com.mt/18110217?position=272"
                # ref: "18110217"
                # external_id: "18110217?position=272" (everything after domain)
                url_parts = listing_url.replace('https://www.indomio.com.mt/', '').replace('http://www.indomio.com.mt/', '')
                
                # Remove fragment if exists
                if '#' in url_parts:
                    url_parts = url_parts.split('#')[0]
                
                # ref is just the number part
                ref_match = re.search(r'(\d+)', url_parts)
                property_data['ref'] = ref_match.group(1) if ref_match else url_parts.split('?')[0]
                
                # external_id is the full path
                property_data['external_id'] = url_parts
                
                logger.info(f"Ref: {property_data['ref']}, External ID: {property_data['external_id']}")
            except Exception as e:
                logger.warning(f"Could not extract ref/external_id: {e}")
                property_data['ref'] = None
                property_data['external_id'] = listing_url
            
            # Title from h1 inside div.columns.col-sm-8
            try:
                title_h1 = new_page.locator('div.columns.col-sm-8 h1')
                if await title_h1.count() > 0:
                    property_data['title'] = (await title_h1.inner_text()).strip()
                    logger.info(f"Title: {property_data['title']}")
                else:
                    property_data['title'] = None
            except Exception as e:
                logger.warning(f"Could not extract title: {e}")
                property_data['title'] = None
            
            # Size, bedrooms, bathrooms from ul.property__top__features li
            try:
                features_ul = new_page.locator('ul.property__top__features')
                feature_items = features_ul.locator('li')
                feature_count = await feature_items.count()
                
                property_data['size'] = None
                property_data['bedrooms'] = None
                property_data['bathrooms'] = None
                
                for i in range(feature_count):
                    try:
                        feature_text = (await feature_items.nth(i).inner_text()).strip().lower()
                        
                        if 'bedroom' in feature_text:
                            # Extract number from "3 bedrooms"
                            bedroom_match = re.search(r'(\d+)', feature_text)
                            property_data['bedrooms'] = bedroom_match.group(1) if bedroom_match else None
                        elif 'bathroom' in feature_text:
                            # Extract number from "2 bathrooms"
                            bathroom_match = re.search(r'(\d+)', feature_text)
                            property_data['bathrooms'] = bathroom_match.group(1) if bathroom_match else None
                        else:
                            # This is size - remove <sup> content and extract number
                            # Get the raw HTML to remove sup content
                            feature_html = await feature_items.nth(i).inner_html()
                            # Remove sup tags and their content
                            feature_clean = re.sub(r'<sup>.*?</sup>', '', feature_html)
                            # Extract text
                            feature_clean_text = re.sub(r'<[^>]+>', '', feature_clean).strip()
                            # Extract only number
                            size_match = re.search(r'(\d+(?:\.\d+)?)', feature_clean_text)
                            property_data['size'] = size_match.group(1) if size_match else None
                    except Exception as e:
                        logger.warning(f"Error extracting feature {i}: {e}")
                
                logger.info(f"Bedrooms: {property_data['bedrooms']}, Bathrooms: {property_data['bathrooms']}, Size: {property_data['size']}")
            except Exception as e:
                logger.warning(f"Could not extract features: {e}")
                property_data['size'] = None
                property_data['bedrooms'] = None
                property_data['bathrooms'] = None
            
            # Price from span.price inside div.property__top__price
            try:
                price_span = new_page.locator('div.property__top__price span.price')
                if await price_span.count() > 0:
                    price_text = (await price_span.inner_text()).strip()
                    # Extract only numbers: "€ 593,470" -> "593470"
                    price_clean = re.sub(r'[^\d]', '', price_text)
                    property_data['price'] = price_clean if price_clean else None
                    logger.info(f"Price: {property_data['price']}")
                else:
                    property_data['price'] = None
            except Exception as e:
                logger.warning(f"Could not extract price: {e}")
                property_data['price'] = None
            
            # Property description from first div.property__section__content
            try:
                desc_div = new_page.locator('div.property__section__content').first
                if await desc_div.count() > 0:
                    property_data['property_description'] = (await desc_div.inner_text()).strip()
                    logger.info(f"Description length: {len(property_data['property_description'])} characters")
                else:
                    property_data['property_description'] = None
            except Exception as e:
                logger.warning(f"Could not extract property description: {e}")
                property_data['property_description'] = None
            
            # Contact number from a href in li.property__actions__mobile-only.mobile-half
            try:
                contact_link = new_page.locator('li.property__actions__mobile-only.mobile-half a')
                if await contact_link.count() > 0:
                    href = await contact_link.get_attribute('href')
                    if href and 'tel:' in href:
                        # "tel:+35699451255" -> "+35699451255"
                        property_data['contact_num'] = href.replace('tel:', '').strip()
                        logger.info(f"Contact number: {property_data['contact_num']}")
                    else:
                        property_data['contact_num'] = None
                else:
                    property_data['contact_num'] = None
            except Exception as e:
                logger.warning(f"Could not extract contact number: {e}")
                property_data['contact_num'] = None
            
            # Image links from a href in div.property__gallery__thumb (limit to 5)
            try:
                image_links = []
                gallery_thumbs = new_page.locator('div.property__gallery__thumb a')
                thumb_count = await gallery_thumbs.count()
                logger.info(f"Found {thumb_count} image thumbnails")
                
                for i in range(min(thumb_count, 5)):
                    try:
                        href = await gallery_thumbs.nth(i).get_attribute('href')
                        if href:
                            if not href.startswith('http'):
                                href = urljoin('https://www.indomio.com.mt/', href)
                            image_links.append(href)
                    except Exception as e:
                        logger.warning(f"Error extracting image {i}: {e}")
                
                # Store as JSON
                property_data['image_links'] = json.dumps(image_links) if image_links else json.dumps([])
                logger.info(f"Found {len(image_links)} images")
                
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


async def scrape_location_page(context, location_url, location_name):
    """
    Scrape all listings from a location page with pagination
    
    Args:
        context: Browser context
        location_url: URL of the location page
        location_name: Name of the location
        
    Returns:
        List of property data dictionaries
    """
    all_properties = []
    
    try:
        logger.info(f"Processing location: {location_name} - {location_url}")
        
        page = await context.new_page()
        await page.goto(location_url, wait_until='domcontentloaded', timeout=60000)
        await page.wait_for_load_state('domcontentloaded')
        await asyncio.sleep(2)
        
        page_num = 1
        
        while True:
            logger.info(f"Processing page {page_num} for location: {location_name}")
            
            # Find all property links in h3.property__title a
            property_links = page.locator('h3.property__title a')
            property_count = await property_links.count()
            
            if property_count == 0:
                logger.warning(f"No properties found on page {page_num} for {location_name}")
                break
            
            logger.info(f"Found {property_count} properties on page {page_num}")
            
            # Get all listing URLs
            listing_urls = []
            for i in range(property_count):
                try:
                    href = await property_links.nth(i).get_attribute('href')
                    if href:
                        if not href.startswith('http'):
                            href = urljoin('https://www.indomio.com.mt/', href)
                        listing_urls.append(href)
                except Exception as e:
                    logger.warning(f"Could not get href: {e}")
            
            logger.info(f"Collected {len(listing_urls)} listing URLs from page {page_num}")
            
            # Scrape all listings from this page in batches of 5
            batch_size = 5
            for batch_start in range(0, len(listing_urls), batch_size):
                batch_end = min(batch_start + batch_size, len(listing_urls))
                batch_urls = listing_urls[batch_start:batch_end]
                
                logger.info(f"Processing batch {batch_start+1}-{batch_end} of {len(listing_urls)} listings")
                
                # Create tasks for current batch
                tasks = [scrape_single_listing(context, url, location_name) for url in batch_urls]
                
                # Execute batch in parallel
                batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Process results
                for result in batch_results:
                    if isinstance(result, dict):
                        all_properties.append(result)
                        save_to_csv([result])
                        save_to_json([result])
                    elif isinstance(result, Exception):
                        logger.error(f"Listing failed with exception: {result}")
                
                # Small delay between batches
                if batch_end < len(listing_urls):
                    await asyncio.sleep(1)
            
            # Check for next page button
            next_button = page.locator('li.next.enabled')
            if await next_button.count() > 0:
                logger.info(f"Found next page button, navigating to page {page_num + 1}")
                try:
                    await next_button.click()
                    await page.wait_for_load_state('domcontentloaded')
                    await asyncio.sleep(2)
                    page_num += 1
                except Exception as e:
                    logger.warning(f"Error clicking next button: {e}")
                    break
            else:
                logger.info(f"No more pages for location: {location_name}")
                break
        
        await page.close()
        
    except Exception as e:
        logger.error(f"Error scraping location {location_name}: {e}", exc_info=True)
    
    return all_properties


async def scrape_indomio():
    """
    Scrape Indomio properties
    """
    # Clear existing data files at the start of the run
    clear_data_files()
    
    async with async_playwright() as p:
        # Launch browser
        browser = await p.chromium.launch(
            channel='chrome',
            headless=False,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu'
            ]
        )
        
        # Random viewport sizes to avoid detection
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
            page = await context.new_page()
            # delay = random.uniform(2, 5)
            
            
            # Navigate to main page
            logger.info(f"Navigating to {INDOMIO_URL}")
            await page.goto(INDOMIO_URL, wait_until='domcontentloaded', timeout=60000)
            await asyncio.sleep(30)
            await page.wait_for_load_state('domcontentloaded')
            await asyncio.sleep(2)
            
            # Press Escape key to close any popups
            logger.info("Pressing Escape key to close popups")
            await page.keyboard.press('Escape')
            await asyncio.sleep(2)
            
            # Find all ul.list.list--unstyled
            location_lists = page.locator('ul.list.list--unstyled')
            list_count = await location_lists.count()
            logger.info(f"Found {list_count} location lists")
            
            all_properties_data = []
            
            # Process each ul.list.list--unstyled
            for list_idx in range(list_count):
                logger.info(f"Processing location list {list_idx + 1} of {list_count}")
                
                # Re-query the lists (in case of page changes)
                location_lists = page.locator('ul.list.list--unstyled')
                current_list = location_lists.nth(list_idx)
                
                # Get all li elements in this list
                location_items = current_list.locator('li')
                location_count = await location_items.count()
                logger.info(f"Found {location_count} locations in list {list_idx + 1}")
                
                # Get location data (href and text)
                locations = []
                for i in range(location_count):
                    try:
                        li_item = location_items.nth(i)
                        link = li_item.locator('a')
                        if await link.count() > 0:
                            href = await link.get_attribute('href')
                            text = (await link.inner_text()).strip()
                            if href:
                                if not href.startswith('http'):
                                    href = urljoin('https://www.indomio.com.mt/', href)
                                locations.append({'url': href, 'name': text})
                    except Exception as e:
                        logger.warning(f"Error extracting location {i}: {e}")
                
                logger.info(f"Collected {len(locations)} locations from list {list_idx + 1}")
                
                # Process locations in batches of 3
                batch_size = 3
                for batch_start in range(0, len(locations), batch_size):
                    batch_end = min(batch_start + batch_size, len(locations))
                    batch_locations = locations[batch_start:batch_end]
                    
                    logger.info(f"Processing location batch {batch_start+1}-{batch_end} of {len(locations)}")
                    
                    # Create tasks for current batch
                    tasks = [
                        scrape_location_page(context, loc['url'], loc['name']) 
                        for loc in batch_locations
                    ]
                    
                    # Execute batch in parallel
                    batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                    
                    # Collect results
                    for result in batch_results:
                        if isinstance(result, list):
                            all_properties_data.extend(result)
                        elif isinstance(result, Exception):
                            logger.error(f"Location failed with exception: {result}")
                    
                    # Small delay between location batches
                    if batch_end < len(locations):
                        await asyncio.sleep(2)
            
            await page.close()
            await context.close()
            
            logger.info(f"Scraping completed! Total properties scraped: {len(all_properties_data)}")
            
        except Exception as e:
            logger.error(f"Error during Indomio scraping: {e}", exc_info=True)
            raise
        finally:
            await browser.close()


def save_to_csv(data, filename='indomio_listings.csv'):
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
        'price', 'currency', 'size', 'property_description', 'ref',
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


def save_to_json(data, filename='indomio_listings.json'):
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
    csv_file = DATA_DIR / 'indomio_listings.csv'
    json_file = DATA_DIR / 'indomio_listings.json'
    
    if csv_file.exists():
        csv_file.unlink()
        logger.info(f"Cleared existing CSV file: {csv_file}")
    
    if json_file.exists():
        json_file.unlink()
        logger.info(f"Cleared existing JSON file: {json_file}")


if __name__ == "__main__":
    asyncio.run(scrape_indomio())
