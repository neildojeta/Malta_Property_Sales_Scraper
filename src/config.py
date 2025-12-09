"""
Configuration module for Malta Property Aggregator
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Malta Platform URLs from .env
PROPERTY_MARKET_URL = os.getenv('PROPERTY_MARKET_URL')
MALTA_PROPERTY_URL = os.getenv('MALTA_PROPERTY_URL')
FRANK_SALT_URL = os.getenv('FRANK_SALT_URL')
REMAX_URL = os.getenv('REMAX_URL')
BENESTATES_URL = os.getenv('BENESTATES_URL')
INDOMIO_URL = os.getenv('INDOMIO_URL')
DHALIA_URL = os.getenv('DHALIA_URL')

# Cyprus Platform URLs from .env
BAZARAKI_URL = os.getenv('BAZARAKI_URL')
BUYSELLCY_URL = os.getenv('BUYSELLCY_URL')

# Evomi Proxy Configuration
EVOMI_API_KEY = os.getenv('EVOMI_API_KEY')
EVOMI_USERNAME = os.getenv('EVOMI_USERNAME')    
EVOMI_PASSWORD = os.getenv('EVOMI_PASSWORD')

SCRAPE_EMAIL = os.getenv('SCRAPE_EMAIL')
SCRAPE_API_KEY = os.getenv('SCRAPE_API_KEY')

# 2Captcha API Key
TWOCAPTCHA_API_KEY = os.getenv('TWOCAPTCHA_API_KEY')