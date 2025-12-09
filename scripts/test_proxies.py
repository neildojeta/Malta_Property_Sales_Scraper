"""
Test script for EVOMI proxy endpoints
"""
import sys
import asyncio
import aiohttp
import time
import json
from datetime import datetime
from pathlib import Path

# Add src to path to import config
sys.path.append(str(Path(__file__).parent.parent))

from src.config import EVOMI_USERNAME, EVOMI_PASSWORD, EVOMI_API_KEY
from scripts.p_logging import get_logger

logger = get_logger('proxy_tester')

# EVOMI proxy endpoints to test
EVOMI_PROXIES = [
    'residential-proxy.evomi.com:8000',
    'residential-proxy.evomi.com:8001', 
    'residential-proxy.evomi.com:8002',
    'residential-proxy.evomi.com:8003',
    'residential-proxy.evomi.com:8004',
    'residential-proxy.evomi.com:8005',
    'residential-proxy.evomi.com:8006',
    'residential-proxy.evomi.com:8007',
    'residential-proxy.evomi.com:8008',
    'residential-proxy.evomi.com:8009'
]

# Test URLs
TEST_URLS = [
    'http://httpbin.org/ip',  # Returns IP address
    'http://httpbin.org/headers',  # Returns headers
    'https://franksalt.com.mt',  # Target website
    'https://www.propertymarket.com.mt',  # Another target
    'https://maltaproperty.com'  # Another target
]

class ProxyTester:
    def __init__(self):
        self.working_proxies = []
        self.failed_proxies = []
        self.auth_test_results = {}
        
    async def test_evomi_credentials(self):
        """Test EVOMI API key and authentication separately"""
        logger.info("\n" + "="*50)
        logger.info("TESTING EVOMI CREDENTIALS")
        logger.info("="*50)
        
        # Check if credentials are available
        if not EVOMI_USERNAME or not EVOMI_PASSWORD:
            logger.error("❌ EVOMI_USERNAME or EVOMI_PASSWORD not found in config")
            return False
        
        if not EVOMI_API_KEY:
            logger.warning("⚠️ EVOMI_API_KEY not found in config (may not be required for proxy auth)")
        
        logger.info(f"📋 Testing credentials:")
        logger.info(f"  Username: {EVOMI_USERNAME}")
        logger.info(f"  Password: {'*' * len(EVOMI_PASSWORD)}")
        logger.info(f"  API Key: {('*' * len(EVOMI_API_KEY)) if EVOMI_API_KEY else 'Not provided'}")
        
        # Test API key endpoint if available
        api_test_result = await self.test_api_key()
        
        # Test basic proxy authentication
        auth_test_result = await self.test_proxy_authentication()
        
        return api_test_result or auth_test_result
    
    async def test_api_key(self):
        """Test EVOMI API key with their API endpoint"""
        if not EVOMI_API_KEY:
            logger.info("⏭️ Skipping API key test (no API key provided)")
            return None
        
        logger.info("\n🔑 Testing EVOMI API Key...")
        
        try:
            # Test common EVOMI API endpoints
            api_endpoints = [
                'https://api.evomi.com/v1/status',
                'https://api.evomi.com/status',
                'https://evomi.com/api/v1/status',
                'https://api.evomi.com/v1/account',
                'https://api.evomi.com/account'
            ]
            
            headers = {
                'Authorization': f'Bearer {EVOMI_API_KEY}',
                'X-API-Key': EVOMI_API_KEY,
                'Content-Type': 'application/json'
            }
            
            async with aiohttp.ClientSession() as session:
                for endpoint in api_endpoints:
                    try:
                        logger.info(f"  Testing endpoint: {endpoint}")
                        async with session.get(endpoint, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as response:
                            status = response.status
                            content = await response.text()
                            
                            if status == 200:
                                logger.info(f"  ✅ API Key valid - Status: {status}")
                                logger.info(f"  📄 Response: {content[:200]}...")
                                self.auth_test_results['api_key'] = {
                                    'status': 'SUCCESS',
                                    'endpoint': endpoint,
                                    'response_code': status,
                                    'response': content[:500]
                                }
                                return True
                            elif status == 401:
                                logger.warning(f"  ❌ API Key invalid - Status: {status} (Unauthorized)")
                                self.auth_test_results['api_key'] = {
                                    'status': 'UNAUTHORIZED',
                                    'endpoint': endpoint,
                                    'response_code': status,
                                    'response': content
                                }
                            elif status == 404:
                                logger.info(f"  ℹ️ Endpoint not found - Status: {status}")
                            else:
                                logger.warning(f"  ⚠️ Unexpected status - Status: {status}")
                                
                    except Exception as e:
                        logger.info(f"  ℹ️ Endpoint failed: {e}")
                        
            logger.warning("❌ No valid API endpoints found")
            return False
            
        except Exception as e:
            logger.error(f"❌ API key test failed: {e}")
            self.auth_test_results['api_key'] = {
                'status': 'ERROR',
                'error': str(e)
            }
            return False
    
    async def test_proxy_authentication(self):
        """Test proxy authentication with a simple request"""
        logger.info("\n🔐 Testing Proxy Authentication...")
        
        # Test with first proxy endpoint
        test_proxy = EVOMI_PROXIES[0]
        proxy_url = f'http://{EVOMI_USERNAME}:{EVOMI_PASSWORD}@{test_proxy}'
        
        test_endpoints = [
            'http://httpbin.org/ip',
            'https://api.ipify.org?format=json',
            'http://icanhazip.com'
        ]
        
        for endpoint in test_endpoints:
            try:
                logger.info(f"  Testing auth with: {endpoint}")
                
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        endpoint,
                        proxy=proxy_url,
                        timeout=aiohttp.ClientTimeout(total=15),
                        headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
                    ) as response:
                        status = response.status
                        
                        if status == 200:
                            content = await response.text()
                            logger.info(f"  ✅ Proxy auth successful - Status: {status}")
                            logger.info(f"  🌐 Proxy IP response: {content.strip()}")
                            
                            self.auth_test_results['proxy_auth'] = {
                                'status': 'SUCCESS',
                                'proxy': test_proxy,
                                'endpoint': endpoint,
                                'response_code': status,
                                'ip_response': content.strip()
                            }
                            return True
                            
                        elif status == 407:
                            logger.error(f"  ❌ Proxy authentication failed - Status: {status} (Proxy Authentication Required)")
                            self.auth_test_results['proxy_auth'] = {
                                'status': 'AUTH_FAILED',
                                'proxy': test_proxy,
                                'response_code': status
                            }
                            
                        elif status == 403:
                            logger.error(f"  ❌ Proxy forbidden - Status: {status}")
                            self.auth_test_results['proxy_auth'] = {
                                'status': 'FORBIDDEN', 
                                'proxy': test_proxy,
                                'response_code': status
                            }
                        else:
                            logger.warning(f"  ⚠️ Unexpected response - Status: {status}")
                            
            except asyncio.TimeoutError:
                logger.warning(f"  ⏰ Timeout connecting through proxy")
            except Exception as e:
                logger.warning(f"  ❌ Auth test failed: {e}")
                
        self.auth_test_results['proxy_auth'] = {
            'status': 'FAILED',
            'error': 'All authentication tests failed'
        }
        return False
        
    async def test_single_proxy(self, proxy_endpoint, test_url, timeout=30):
        """Test a single proxy endpoint with a specific URL"""
        proxy_url = f'http://{EVOMI_USERNAME}:{EVOMI_PASSWORD}@{proxy_endpoint}'
        
        try:
            connector = aiohttp.TCPConnector(limit=1)
            async with aiohttp.ClientSession(
                connector=connector,
                timeout=aiohttp.ClientTimeout(total=timeout)
            ) as session:
                start_time = time.time()
                
                async with session.get(
                    test_url,
                    proxy=proxy_url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                    }
                ) as response:
                    response_time = time.time() - start_time
                    status = response.status
                    
                    if status == 200:
                        # Try to read a bit of content
                        content = await response.text()
                        content_length = len(content)
                        
                        return {
                            'proxy': proxy_endpoint,
                            'url': test_url,
                            'status': 'SUCCESS',
                            'http_status': status,
                            'response_time': round(response_time, 2),
                            'content_length': content_length,
                            'ip_info': self._extract_ip_info(content, test_url)
                        }
                    else:
                        return {
                            'proxy': proxy_endpoint,
                            'url': test_url,
                            'status': 'HTTP_ERROR',
                            'http_status': status,
                            'response_time': round(response_time, 2),
                            'error': f'HTTP {status}'
                        }
                        
        except asyncio.TimeoutError:
            return {
                'proxy': proxy_endpoint,
                'url': test_url,
                'status': 'TIMEOUT',
                'error': f'Timeout after {timeout}s'
            }
        except Exception as e:
            return {
                'proxy': proxy_endpoint,
                'url': test_url,
                'status': 'ERROR',
                'error': str(e)
            }
    
    def _extract_ip_info(self, content, test_url):
        """Extract IP information from httpbin responses"""
        if 'httpbin.org/ip' in test_url:
            try:
                import json
                data = json.loads(content)
                return data.get('origin', 'Unknown')
            except:
                return 'Parse error'
        return None
    
    async def test_all_proxies(self):
        """Test all proxy endpoints with all test URLs"""
        logger.info(f"Testing {len(EVOMI_PROXIES)} proxy endpoints with {len(TEST_URLS)} URLs")
        logger.info(f"Using credentials: {EVOMI_USERNAME}:{'*' * len(EVOMI_PASSWORD)}")
        
        results = []
        
        for i, proxy in enumerate(EVOMI_PROXIES):
            logger.info(f"\n--- Testing Proxy {i+1}/{len(EVOMI_PROXIES)}: {proxy} ---")
            
            proxy_results = []
            proxy_working = False
            
            for test_url in TEST_URLS:
                logger.info(f"Testing {proxy} with {test_url}")
                result = await self.test_single_proxy(proxy, test_url)
                proxy_results.append(result)
                
                if result['status'] == 'SUCCESS':
                    logger.info(f"✅ SUCCESS - Status: {result['http_status']}, "
                              f"Time: {result['response_time']}s, "
                              f"Size: {result['content_length']} bytes"
                              + (f", IP: {result['ip_info']}" if result['ip_info'] else ""))
                    proxy_working = True
                else:
                    logger.warning(f"❌ FAILED - Status: {result['status']}, Error: {result.get('error', 'Unknown')}")
                
                # Small delay between requests
                await asyncio.sleep(1)
            
            results.extend(proxy_results)
            
            if proxy_working:
                self.working_proxies.append(proxy)
                logger.info(f"✅ Proxy {proxy} is WORKING")
            else:
                self.failed_proxies.append(proxy)
                logger.error(f"❌ Proxy {proxy} FAILED all tests")
            
            # Delay between proxies
            await asyncio.sleep(2)
        
        return results
    
    def print_summary(self, results):
        """Print a summary of proxy test results"""
        print(f"\n{'='*60}")
        print("PROXY TEST SUMMARY")
        print(f"{'='*60}")
        
        print(f"\n🟢 Working Proxies ({len(self.working_proxies)}):")
        for proxy in self.working_proxies:
            print(f"  ✅ {proxy}")
        
        print(f"\n🔴 Failed Proxies ({len(self.failed_proxies)}):")
        for proxy in self.failed_proxies:
            print(f"  ❌ {proxy}")
        
        # Success rate by URL
        print(f"\n📊 Success Rate by Test URL:")
        for test_url in TEST_URLS:
            url_results = [r for r in results if r['url'] == test_url]
            successful = [r for r in url_results if r['status'] == 'SUCCESS']
            success_rate = (len(successful) / len(url_results)) * 100 if url_results else 0
            print(f"  {test_url}: {len(successful)}/{len(url_results)} ({success_rate:.1f}%)")
        
        # Overall statistics
        total_tests = len(results)
        successful_tests = len([r for r in results if r['status'] == 'SUCCESS'])
        overall_success_rate = (successful_tests / total_tests) * 100 if total_tests else 0
        
        print(f"\n📈 Overall Statistics:")
        print(f"  Total Tests: {total_tests}")
        print(f"  Successful: {successful_tests}")
        print(f"  Failed: {total_tests - successful_tests}")
        print(f"  Success Rate: {overall_success_rate:.1f}%")
        
        # Response time analysis for successful tests
        successful_results = [r for r in results if r['status'] == 'SUCCESS']
        if successful_results:
            response_times = [r['response_time'] for r in successful_results]
            avg_response_time = sum(response_times) / len(response_times)
            min_response_time = min(response_times)
            max_response_time = max(response_times)
            
            print(f"\n⏱️  Response Time Analysis:")
            print(f"  Average: {avg_response_time:.2f}s")
            print(f"  Fastest: {min_response_time:.2f}s")
    async def generate_comprehensive_report(self, results):
        """Generate comprehensive test report with authentication and proxy results"""
        import json
        from datetime import datetime
        
        total_proxies = len(EVOMI_PROXIES)
        working_count = len(self.working_proxies)
        failed_count = len(self.failed_proxies)
        success_rate = (working_count / total_proxies) * 100 if total_proxies > 0 else 0
        
        logger.info("\n" + "="*60)
        logger.info("COMPREHENSIVE TEST REPORT")
        logger.info("="*60)
        
        # Authentication Results
        logger.info("\n🔐 AUTHENTICATION RESULTS:")
        for auth_type, result in self.auth_test_results.items():
            status = result.get('status', 'UNKNOWN')
            if status == 'SUCCESS':
                logger.info(f"  ✅ {auth_type.upper()}: VALID")
                if auth_type == 'proxy_auth' and 'ip_response' in result:
                    logger.info(f"     Proxy IP: {result['ip_response']}")
            elif status in ['UNAUTHORIZED', 'AUTH_FAILED']:
                logger.info(f"  ❌ {auth_type.upper()}: INVALID CREDENTIALS")
            elif status == 'FORBIDDEN':
                logger.info(f"  ⚠️ {auth_type.upper()}: ACCESS DENIED")
            elif status == 'ERROR':
                logger.info(f"  ❓ {auth_type.upper()}: ERROR - {result.get('error', 'Unknown')}")
            else:
                logger.info(f"  ❓ {auth_type.upper()}: {status}")
        
        # Proxy Results Summary
        logger.info(f"\n📊 PROXY ENDPOINT RESULTS:")
        logger.info(f"  Total Proxies: {total_proxies}")
        logger.info(f"  Working Proxies: {working_count}")
        logger.info(f"  Failed Proxies: {failed_count}")
        logger.info(f"  Success Rate: {success_rate:.1f}%")
        
        if self.working_proxies:
            logger.info(f"\n✅ Working Proxies:")
            for proxy in self.working_proxies:
                logger.info(f"  - {proxy}")
        
        if self.failed_proxies:
            logger.info(f"\n❌ Failed Proxies:")
            for proxy in self.failed_proxies:
                logger.info(f"  - {proxy}")
        
        # Success rate by URL
        logger.info(f"\n📈 Success Rate by Test URL:")
        for test_url in TEST_URLS:
            url_results = [r for r in results if r['url'] == test_url]
            successful = [r for r in url_results if r['status'] == 'SUCCESS']
            success_rate_url = (len(successful) / len(url_results)) * 100 if url_results else 0
            logger.info(f"  {test_url}: {len(successful)}/{len(url_results)} ({success_rate_url:.1f}%)")
        
        # Recommendations
        logger.info(f"\n💡 RECOMMENDATIONS:")
        auth_success = any(result.get('status') == 'SUCCESS' for result in self.auth_test_results.values())
        
        if working_count == 0:
            logger.info("  🔧 No working proxies found. Check credentials and network connectivity.")
        elif working_count < total_proxies:
            logger.info(f"  ⚠️ Only {working_count}/{total_proxies} proxies working. Consider investigating failed endpoints.")
        else:
            logger.info("  🎉 All proxy endpoints working correctly!")
            
        if not auth_success:
            logger.info("  🔐 Authentication issues detected. Verify username, password, and API key.")
        else:
            logger.info("  🔐 Authentication validated successfully!")
            
        if auth_success and working_count > 0:
            logger.info("  ✅ System is ready for production scraping!")
        
        # Save comprehensive results
        comprehensive_results = {
            'timestamp': datetime.now().isoformat(),
            'authentication_results': self.auth_test_results,
            'proxy_summary': {
                'total_proxies': total_proxies,
                'working_proxies': self.working_proxies,
                'failed_proxies': self.failed_proxies,
                'success_rate': success_rate
            },
            'detailed_proxy_results': results,
            'recommendations': {
                'authentication_valid': auth_success,
                'all_proxies_working': working_count == total_proxies,
                'partial_proxy_failure': 0 < working_count < total_proxies,
                'complete_proxy_failure': working_count == 0,
                'production_ready': auth_success and working_count > 0
            }
        }
        
        # Save to file
        results_file = Path(__file__).parent.parent / 'data' / 'proxy_test_results.json'
        results_file.parent.mkdir(exist_ok=True)
        
        try:
            with open(results_file, 'w') as f:
                json.dump(comprehensive_results, f, indent=2)
            logger.info(f"\n💾 Comprehensive results saved to: {results_file}")
        except Exception as e:
            logger.error(f"❌ Failed to save results: {e}")
        
        return comprehensive_results

async def main():
    """Main function to run comprehensive proxy and authentication tests"""
    if not EVOMI_USERNAME or not EVOMI_PASSWORD:
        logger.error("EVOMI credentials not found in config. Please check your .env file.")
        return
    
    tester = ProxyTester()
    
    try:
        # First, test authentication
        logger.info("🚀 Starting EVOMI Authentication and Proxy Tests...")
        credentials_valid = await tester.test_evomi_credentials()
        
        if not credentials_valid:
            logger.error("❌ EVOMI credentials validation failed. Proxy tests may not work correctly.")
        else:
            logger.info("✅ EVOMI credentials validated successfully!")
        
        # Continue with proxy endpoint tests
        logger.info("\n" + "="*50)
        logger.info("TESTING PROXY ENDPOINTS")
        logger.info("="*50)
        
        results = await tester.test_all_proxies()
        tester.print_summary(results)
        
        # Generate comprehensive report
        await tester.generate_comprehensive_report(results)
        
    except Exception as e:
        logger.error(f"Error during proxy testing: {e}", exc_info=True)

if __name__ == "__main__":
    asyncio.run(main())