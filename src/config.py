"""
Configuration module for Malta Property Aggregator
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Platform URLs from .env
PROPERTY_MARKET_URL = os.getenv('PROPERTY_MARKET_URL')
MALTA_PROPERTY_URL = os.getenv('MALTA_PROPERTY_URL')
