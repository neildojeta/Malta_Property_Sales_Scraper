"""
Database configuration for Supabase connection
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from supabase import create_client, Client

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Supabase configuration from .env
SUPABASE_URL = os.getenv('SUPABASE')
SUPABASE_KEY = os.getenv('KEY')

def get_supabase_client() -> Client:
    """
    Create and return a Supabase client instance
    
    Returns:
        Client: Supabase client instance
    
    Raises:
        ValueError: If SUPABASE_URL or SUPABASE_KEY are not set
    """
    if not SUPABASE_URL:
        raise ValueError("SUPABASE environment variable not set")
    
    if not SUPABASE_KEY:
        raise ValueError("KEY environment variable not set")
    
    try:
        supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
        return supabase
    except Exception as e:
        raise ConnectionError(f"Failed to create Supabase client: {e}")

def test_connection():
    """
    Test the Supabase connection by trying to connect
    
    Returns:
        bool: True if connection successful, False otherwise
    """
    try:
        supabase = get_supabase_client()
        # Try a simple query to test connection
        result = supabase.table('platforms').select('*').limit(1).execute()
        print("✅ Successfully connected to Supabase!")
        print(f"Connection URL: {SUPABASE_URL}")
        return True
    except Exception as e:
        print(f"❌ Failed to connect to Supabase: {e}")
        return False

if __name__ == "__main__":
    print("Testing Supabase connection...")
    test_connection()


# in `listings` table, the the `id` column is from `ref` column of the csv files. Take note of these conditions:
# - save the `id` and `base_url` from platforms.csv into `id` and `base_url` variables.
# - check if `base_url` is in `listing_url` of the csv files aside from `platforms.csv`. 