# Malta Property Aggregator

A comprehensive property listing aggregator for Malta that scrapes multiple real estate websites and stores the data in a Supabase PostgreSQL database.

## Features

- **Multi-Platform Scraping**: Scrapes Property Market Malta and Malta Property websites
- **Parallel Processing**: Concurrent scraping with configurable batch sizes for optimal performance
- **Data Normalization**: Standardized property data across different platforms
- **Database Integration**: Stores data in Supabase PostgreSQL with proper relationships
- **Status Monitoring**: Weekly status checks to detect inactive listings
- **Data Export**: CSV and JSON export capabilities
- **Comprehensive Logging**: Detailed logging for monitoring and debugging

## Project Structure

```
Malta_Aggregator/
├── data/                           # CSV/JSON output files
├── ingestion/                      # Database upload utilities
│   ├── base_scraper.py            # Platform ID mapping utilities
│   └── db_upload.py               # CSV to database upload script
├── logs/                          # Application logs
├── scrapers/                      # Website scraping modules
│   ├── malta_property.py          # Malta Property scraper
│   └── propertymarket_malta.py    # Property Market Malta scraper
├── scripts/                       # Utility scripts
│   ├── p_logging.py               # Logging configuration
│   ├── run_monthly_refresh.py     # Monthly data refresh
│   └── run_weekly_status_check.py # Weekly listing status check
├── src/                           # Core configuration
│   ├── config.py                  # Environment configuration
│   ├── db_config.py               # Database connection setup
│   └── .env                       # Environment variables (create this)
├── requirements.txt               # Python dependencies
├── supabase_schema.sql           # Database schema
└── README.md                     # This file
```

## Installation

### Prerequisites

- Python 3.8 or higher
- Supabase account and project
- Internet connection for scraping

### 1. Clone the Repository

```bash
git clone <repository-url>
cd Malta_Aggregator
```

### 2. Create Virtual Environment (Recommended)

```bash
python -m venv venv

# On Windows
venv\Scripts\activate

# On Linux/Mac
source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Install Playwright Browsers

```bash
playwright install chromium
```

### 5. Create Environment Configuration

Create a `.env` file in the `src/` directory:

```bash
# src/.env
PROPERTY_MARKET_URL=https://www.propertymarket.com.mt
MALTA_PROPERTY_URL=https://maltaproperty.com
SUPABASE=your_supabase_url_here
KEY=your_supabase_anon_key_here
```

Replace the Supabase URL and key with your actual Supabase project credentials.

## Database Setup

### 1. Create Supabase Tables

Execute the SQL schema in your Supabase SQL editor:

```bash
# Copy the contents of supabase_schema.sql and run in Supabase SQL editor
```

Or use the Supabase CLI if you have it installed:

```bash
supabase db reset
```

### 2. Test Database Connection

```bash
cd Malta_Aggregator
python src/db_config.py
```

You should see: `✅ Successfully connected to Supabase!`

### 3. Generate Platform Data

```bash
python scripts/generate_platforms.py
```

This creates `data/platforms.csv` with platform UUID mappings.

## Usage

### Running the Scrapers

#### 1. Scrape Property Market Malta

```bash
python scrapers/propertymarket_malta.py
```

#### 2. Scrape Malta Property

```bash
python scrapers/malta_property.py
```

#### 3. Run Both Scrapers (Recommended)

```bash
# Run them sequentially
python scrapers/propertymarket_malta.py && python scrapers/malta_property.py
```

### Upload Data to Database

#### Upload All CSV Files

```bash
python ingestion/db_upload.py
```

#### Upload Only Platforms

```bash
python ingestion/db_upload.py --platforms-only
```

#### Upload Only Listings

```bash
python ingestion/db_upload.py --listings-only
```

#### Clear All Data (Use with Caution)

```bash
python ingestion/db_upload.py --clear
```

### Maintenance Scripts

#### Weekly Status Check

Check for inactive listings (runs automatically weekly):

```bash
python scripts/run_weekly_status_check.py
```

Custom configuration:

```bash
# Check listings older than 14 days
python scripts/run_weekly_status_check.py --days 14

# Dry run without database updates
python scripts/run_weekly_status_check.py --dry-run

# Custom batch size and timeout
python scripts/run_weekly_status_check.py --batch-size 100 --timeout 15
```

#### Monthly Data Refresh

```bash
python scripts/run_monthly_refresh.py
```

## Configuration Options

### Scraper Configuration

Edit the scraper files to adjust:

- **Batch Size**: Number of concurrent browser tabs/operations
- **Delays**: Time between requests to be respectful to servers
- **Testing Limits**: Remove `range(1)` limits for full production runs

### Database Upload Configuration

In `ingestion/db_upload.py`:

- **BATCH_SIZE**: Number of records to upload per batch (default: 100)
- **Retry Logic**: Failed upload retry attempts

### Status Check Configuration

In `scripts/run_weekly_status_check.py`:

- **DAYS_THRESHOLD**: Days before checking listing status (default: 7)
- **MAX_CONCURRENT**: Maximum concurrent HTTP requests (default: 20)
- **REQUEST_TIMEOUT**: HTTP request timeout (default: 10 seconds)

## Data Schema

### Platforms Table

- `id` (UUID): Primary key
- `name` (TEXT): Platform display name
- `country_code` (TEXT): Country code (default: 'MT')
- `base_url` (TEXT): Platform base URL
- `slug` (TEXT): Unique slug identifier
- `source_type` (TEXT): 'scraper' or 'api'

### Listings Table

- `id` (UUID): Primary key
- `platform_id` (UUID): Foreign key to platforms
- `external_id` (TEXT): Reference ID from source platform
- `external_url` (TEXT): Direct URL to listing
- `location` (TEXT): Property location
- `property_type` (TEXT): Type of property
- `bedrooms/bathrooms` (INTEGER): Room counts
- `size` (TEXT): Property size
- `price` (DECIMAL): Property price
- `currency` (TEXT): Price currency (default: 'EUR')
- `title/description` (TEXT): Property details
- `image_urls` (JSONB): Array of image URLs
- `contact_num` (TEXT): Contact information
- `listing_status` (TEXT): 'active' or 'inactive'
- **Timestamps**: Various tracking timestamps

## Monitoring and Logs

### View Logs

```bash
# View recent logs
ls logs/

# Tail live logs during scraping
tail -f logs/scraper_YYYYMMDD.log
```

### Check Database Status

```bash
python src/db_config.py
```

### Monitor Scraping Progress

The scrapers provide detailed console output showing:
- Number of listings found and processed
- Batch progress
- Errors and warnings
- Final statistics

## Troubleshooting

### Common Issues

#### 1. Browser Not Found

```bash
playwright install chromium
```

#### 2. Supabase Connection Failed

- Verify `.env` file exists in `src/` directory
- Check Supabase URL and key are correct
- Ensure Supabase project is active

#### 3. Import Errors

```bash
# Ensure you're in the correct directory
cd Malta_Aggregator

# Check Python path
python -c "import sys; print(sys.path)"
```

#### 4. Scraping Timeouts

- Increase timeouts in scraper configuration
- Check internet connection
- Verify target websites are accessible

#### 5. Database Upload Errors

- Check CSV files exist in `data/` directory
- Verify platforms.csv is uploaded first
- Check database schema matches

### Performance Optimization

#### For Large Datasets

1. **Increase Batch Sizes**: Modify `BATCH_SIZE` in upload scripts
2. **Parallel Processing**: Adjust concurrent limits in scrapers
3. **Database Indexing**: Schema includes optimized indexes
4. **Memory Management**: Process in chunks for large datasets

#### For Faster Scraping

1. **Remove Testing Limits**: Change `range(1)` to full ranges in production
2. **Increase Concurrent Tabs**: Modify batch sizes in scrapers
3. **Optimize Selectors**: Use more specific CSS selectors
4. **Headless Mode**: Set `headless=True` in Playwright configuration

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## Support

For issues and questions:
1. Check this README
2. Review logs in `logs/` directory
3. Test database connection with `python src/db_config.py`
4. Open an issue with detailed error information
