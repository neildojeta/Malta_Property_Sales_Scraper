-- Malta Property Aggregator - Supabase PostgreSQL Schema

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Platforms table
CREATE TABLE platforms (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name TEXT NOT NULL,
    country_code TEXT NOT NULL DEFAULT 'MT', -- Malta
    base_url TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL CHECK (source_type IN ('scraper', 'api')),
);

-- Create index on platform slug
CREATE INDEX idx_platforms_slug ON platforms(slug);

-- Listings table (normalized, sale only)
CREATE TABLE listings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Platform reference
    platform_id UUID NOT NULL REFERENCES platforms(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL, -- ref from CSV
    external_url TEXT NOT NULL, -- listing_url from CSV
    
    -- Location
    country_code TEXT NOT NULL DEFAULT 'MT',
    location TEXT, -- location from CSV
    
    -- Transaction type
    transaction_type TEXT NOT NULL DEFAULT 'sale' CHECK (transaction_type IN ('sale', 'rent')),
    
    -- Property details
    property_type TEXT, -- property_type from CSV
    bedrooms INTEGER,
    bathrooms INTEGER,
    size TEXT, -- size from CSV
    
    -- Pricing
    price DECIMAL(12, 2),
    currency TEXT DEFAULT 'EUR',
    
    -- Content
    title TEXT,
    description TEXT, -- property_description from CSV
    image_urls JSONB, -- image_links from CSV (already in JSON format)
    
    -- Contact
    contact_num TEXT,
    
    -- Status tracking
    listing_status TEXT NOT NULL DEFAULT 'active' CHECK (listing_status IN ('active', 'inactive')),
    
    -- Timestamps
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_status_check_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_detail_refresh_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    scraped_at TIMESTAMPTZ, -- from CSV scraped_at field
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Unique constraint on platform + external_id
    UNIQUE(platform_id, external_id)
);

-- Create indexes for common queries
CREATE INDEX idx_listings_platform_id ON listings(platform_id);
CREATE INDEX idx_listings_external_id ON listings(external_id);
CREATE INDEX idx_listings_location ON listings(location);
CREATE INDEX idx_listings_property_type ON listings(property_type);
CREATE INDEX idx_listings_price ON listings(price);
CREATE INDEX idx_listings_status ON listings(listing_status);
CREATE INDEX idx_listings_last_seen_at ON listings(last_seen_at);
CREATE INDEX idx_listings_external_url ON listings(external_url);

-- Composite index for location + property type queries
CREATE INDEX idx_listings_location_property_type ON listings(location, property_type);

-- GIN index for JSONB image_urls
CREATE INDEX idx_listings_image_urls ON listings USING GIN(image_urls);

-- Raw listings table (optional - for debugging and data recovery)
CREATE TABLE raw_listings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    listing_id UUID REFERENCES listings(id) ON DELETE CASCADE,
    platform_id UUID NOT NULL REFERENCES platforms(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    raw_html TEXT, -- for HTML scrapes
    raw_json JSONB, -- for API responses or structured data
    scraped_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_raw_listings_listing_id ON raw_listings(listing_id);
CREATE INDEX idx_raw_listings_platform_id ON raw_listings(platform_id);
CREATE INDEX idx_raw_listings_scraped_at ON raw_listings(scraped_at);

-- Function to automatically update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger for platforms table
CREATE TRIGGER update_platforms_updated_at
    BEFORE UPDATE ON platforms
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger for listings table
CREATE TRIGGER update_listings_updated_at
    BEFORE UPDATE ON listings
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Insert default platform for Property Market Malta
-- INSERT INTO platforms (name, country_code, base_url, slug, source_type)
-- VALUES (
--     'Property Market Malta',
--     'https://www.propertymarket.com.mt',
--     'propertymarket-malta',
--     'scraper'
-- ) ON CONFLICT (slug) DO NOTHING;

-- Comments for documentation
COMMENT ON TABLE platforms IS 'Property listing platforms/sources';
COMMENT ON TABLE listings IS 'Normalized property listings for sale';
COMMENT ON TABLE raw_listings IS 'Raw HTML/JSON data for debugging and recovery';

COMMENT ON COLUMN listings.external_id IS 'Reference ID from the source platform (ref field from CSV)';
COMMENT ON COLUMN listings.external_url IS 'Direct URL to the listing on source platform';
COMMENT ON COLUMN listings.image_urls IS 'JSON array of image URLs';
COMMENT ON COLUMN listings.listing_status IS 'Current status of the listing (active/inactive)';
COMMENT ON COLUMN listings.first_seen_at IS 'When this listing was first scraped';
COMMENT ON COLUMN listings.last_seen_at IS 'When this listing was last observed as active';
COMMENT ON COLUMN listings.last_checked_at IS 'When this listing was last checked (regardless of status)';
COMMENT ON COLUMN listings.last_status_check_at IS 'When the listing status was last verified';
COMMENT ON COLUMN listings.last_detail_refresh_at IS 'When full listing details were last refreshed';
