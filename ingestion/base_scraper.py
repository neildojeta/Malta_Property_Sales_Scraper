"""
Generate platforms CSV and JSON files from .env configuration
"""
import sys
import csv
import json
import uuid
from pathlib import Path
from urllib.parse import urlparse

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from dotenv import dotenv_values
from scripts.p_logging import get_logger

logger = get_logger('base_scraper')

# Load .env file
ENV_PATH = Path(__file__).parent.parent / 'src' / '.env'
env_vars = dotenv_values(ENV_PATH)

# Output directory
DATA_DIR = Path(__file__).parent.parent / 'data'
DATA_DIR.mkdir(exist_ok=True)


def extract_name_from_var(var_name):
    """
    Extract platform name from variable name
    e.g., PROPERTY_MARKET_URL -> Property Market
         REMALTA_API -> Remalta
    """
    # Remove _URL or _API suffix
    name = var_name.replace('_URL', '').replace('_API', '')
    # Replace underscores with spaces and title case
    name = name.replace('_', ' ').title()
    return name


def generate_slug(name):
    """
    Generate slug from platform name
    e.g., Property Market -> property-market
    """
    return name.lower().replace(' ', '-')


def extract_base_url(url):
    """
    Extract base URL (scheme + netloc) from full URL
    Normalizes by removing www. prefix for consistent matching
    e.g., https://www.propertymarket.com.mt/for-sale/ -> https://propertymarket.com.mt
    """
    parsed = urlparse(url)
    netloc = parsed.netloc
    
    # Remove www. prefix for consistent matching
    if netloc.startswith('www.'):
        netloc = netloc[4:]
    
    return f"{parsed.scheme}://{netloc}"


def extract_country_code(url):
    """
    Extract country code from URL domain
    e.g., propertymarket.com.mt -> MT
         maltaproperty.com -> MT (default for Malta domains)
    """
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    
    # Check for .mt domain
    if '.mt' in domain or 'malta' in domain:
        return 'MT'
    
    # Default to MT for this project
    return 'MT'


def determine_source_type(var_name):
    """
    Determine source type from variable name
    URL -> scraper
    API -> api
    """
    if 'URL' in var_name:
        return 'scraper'
    elif 'API' in var_name:
        return 'api'
    return 'scraper'  # default


def generate_platforms():
    """
    Generate platforms data from .env variables
    """
    platforms = []
    
    # Process each environment variable
    for var_name, value in env_vars.items():
        # Only process variables with URL or API in name
        if 'URL' in var_name or 'API' in var_name:
            platform_id = str(uuid.uuid4()) 
            name = extract_name_from_var(var_name)
            country_code = extract_country_code(value)
            base_url = extract_base_url(value)  # Trim to base URL only
            slug = generate_slug(name)
            source_type = determine_source_type(var_name)
            
            platform = {
                'id': platform_id,
                'name': name,
                'country_code': country_code,
                'base_url': base_url,
                'slug': slug,
                'source_type': source_type
            }
            
            platforms.append(platform)
            logger.info(f"Generated platform: {name} ({slug}) - {source_type} - {base_url}")
    
    return platforms


def save_to_csv(platforms, filename='platforms.csv'):
    """Save platforms data to CSV file"""
    filepath = DATA_DIR / filename
    
    fieldnames = ['id', 'name', 'country_code', 'base_url', 'slug', 'source_type']
    
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for platform in platforms:
            writer.writerow(platform)
    
    logger.info(f"Saved {len(platforms)} platforms to {filepath}")


def save_to_json(platforms, filename='platforms.json'):
    """Save platforms data to JSON file"""
    filepath = DATA_DIR / filename
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(platforms, f, indent=2, ensure_ascii=False)
    
    logger.info(f"Saved {len(platforms)} platforms to {filepath}")


def get_platform_id_from_base_url(base_url, platforms_file='platforms.json'):
    """
    Convert base_url to platform_id (UUID) by looking up in platforms data
    
    Args:
        base_url: The base URL to look up (e.g., "https://www.propertymarket.com.mt")
        platforms_file: Path to platforms JSON file
    
    Returns:
        str: Platform UUID if found, None if not found
    """
    filepath = DATA_DIR / platforms_file
    
    if not filepath.exists():
        logger.error(f"Platforms file {filepath} not found")
        return None
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            platforms = json.load(f)
        
        # Extract base URL if full URL provided
        parsed_base_url = extract_base_url(base_url)
        
        # Find platform with matching base_url
        for platform in platforms:
            if platform.get('base_url') == parsed_base_url:
                return platform.get('id')
        
        logger.warning(f"No platform found for base_url: {parsed_base_url}")
        return None
        
    except Exception as e:
        logger.error(f"Error reading platforms file: {e}")
        return None


def get_all_platform_mappings(platforms_file='platforms.json'):
    """
    Get all base_url to platform_id mappings
    
    Returns:
        dict: Dictionary mapping base_url to platform_id
    """
    filepath = DATA_DIR / platforms_file
    
    if not filepath.exists():
        logger.error(f"Platforms file {filepath} not found")
        return {}
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            platforms = json.load(f)
        
        mappings = {}
        for platform in platforms:
            base_url = platform.get('base_url')
            platform_id = platform.get('id')
            if base_url and platform_id:
                mappings[base_url] = platform_id
        
        return mappings
        
    except Exception as e:
        logger.error(f"Error reading platforms file: {e}")
        return {}


if __name__ == "__main__":
    logger.info("Generating platforms from .env configuration...")
    logger.info(f"Loading environment from: {ENV_PATH}")
    
    platforms = generate_platforms()
    
    if platforms:
        save_to_csv(platforms)
        save_to_json(platforms)
        logger.info(f"Successfully generated {len(platforms)} platforms!")
        
        # Demo: Show base_url to platform_id mappings
        logger.info("Base URL to Platform ID mappings:")
        mappings = get_all_platform_mappings()
        for base_url, platform_id in mappings.items():
            logger.info(f"  {base_url} -> {platform_id}")
        
        # Demo: Test lookup function
        logger.info("Testing lookup function:")
        test_url = "https://www.propertymarket.com.mt"
        platform_id = get_platform_id_from_base_url(test_url)
        if platform_id:
            logger.info(f"  {test_url} -> {platform_id}")
        
    else:
        logger.warning("No platforms found in .env file")
