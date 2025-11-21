import json
import argparse
import time
import sys
from pathlib import Path
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# Use undetected-chromedriver for stealth
try:
    import undetected_chromedriver as uc
except ImportError:
    print("Error: Please run 'pip install undetected-chromedriver'")
    sys.exit(1)

# --- CONFIGURATION ---
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

PRODUCTS_FILE = DATA_DIR / "products_list.json"
CURRENT_PRODUCT_FILE = DATA_DIR / "current_product_reviews.json"

# --- UTILITIES ---
class StealthDriver(uc.Chrome):
    """Wrapper to suppress WinError 6 on Windows."""
    def __del__(self):
        try:
            super().__del__()
        except OSError:
            pass

def get_driver(headless=True):
    options = uc.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,900")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument('--blink-settings=imagesEnabled=false')
    
    driver = StealthDriver(options=options, use_subprocess=True)
    return driver

def close_popup(driver):
    try:
        WebDriverWait(driver, 3).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(text(),'✕') or contains(., '×')]"))
        ).click()
    except:
        pass

# --- MODE 1: LISTING (Fast Search) ---
def scrape_listing(query, max_products=10):
    driver = get_driver(headless=True)
    search_url = f"https://www.flipkart.com/search?q={query.replace(' ', '+')}"
    print(f"[Scraper] Searching: {query}")
    
    try:
        driver.get(search_url)
        close_popup(driver)
        time.sleep(3) 

        products = []
        seen_urls = set()
        
        # Find product cards (Container DIVs)
        cards = driver.find_elements(By.XPATH, "//div[contains(@data-id, '')]")
        
        count = 0
        for card in cards:
            try:
                # 1. Get URL
                try:
                    link_el = card.find_element(By.TAG_NAME, "a")
                    raw_url = link_el.get_attribute("href")
                except: continue 
                
                if not raw_url or "/p/" not in raw_url: continue

                # Deduplicate
                clean_url = raw_url.split("?")[0]
                if clean_url in seen_urls: continue
                seen_urls.add(clean_url)

                # 2. Get Name (Robust Strategies)
                name = "Product " + str(count + 1)
                
                # Strategy A: Title Attribute (Most reliable for Grid View)
                try:
                    title_attr = link_el.get_attribute("title")
                    if title_attr and len(title_attr) > 5: name = title_attr
                except: pass

                # Strategy B: Image Alt Text
                if name.startswith("Product"):
                    try:
                        img = card.find_element(By.TAG_NAME, "img")
                        alt = img.get_attribute("alt")
                        if alt and len(alt) > 5: name = alt
                    except: pass

                # Strategy C: CSS Selectors (Tag Agnostic)
                if name.startswith("Product"):
                    selectors = [".KzDlHZ", "._4rR01T", ".s1Q9rs", ".wjcEIp", ".VU-ZEz"]
                    for sel in selectors:
                        try:
                            txt = card.find_element(By.CSS_SELECTOR, sel).text
                            if txt: 
                                name = txt
                                break
                        except: continue

                # 3. Get Price (Clean Integer)
                price = 0
                try:
                    price_text = card.find_element(By.CSS_SELECTOR, ".Nx9bqj, ._30jeq3").text
                    price = int(price_text.replace('\u20b9', '').replace(',', '').replace('₹', '').strip())
                except: pass

                products.append({"name": name, "price": price, "url": raw_url})
                count += 1
                if count >= max_products: break
            except: continue
        
        with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
            json.dump(products, f, indent=2)
        print(f"[Scraper] Saved {len(products)} unique products.")
        
    finally:
        try: driver.quit()
        except: pass

# --- MODE 2: SINGLE PRODUCT (Deep Scrape) ---
def scrape_single_product(url, max_reviews_pages=5):
    print(f"[Scraper] Deep scraping: {url[:40]}...")
    driver = get_driver(headless=True)
    
    try:
        driver.get(url)
        close_popup(driver)
        time.sleep(2)

        # 1. Extract Basic Info
        # Tag-agnostic selectors based on your screenshots
        name_selectors = [".VU-ZEz", ".B_NuCI", "._4rR01T", ".product-title"]
        price_selectors = [".Nx9bqj", "._30jeq3"]
        rating_selectors = ["._3LWZlK", ".XQDdHH"]
        features_selector = ".xFVion ._7eSDEz"

        def get_text(selectors):
            for sel in selectors:
                try:
                    el = driver.find_element(By.CSS_SELECTOR, sel)
                    if el.text.strip(): return el.text.strip()
                except: continue
            return "N/A"

        features = []
        try:
            feature_els = driver.find_elements(By.CSS_SELECTOR, features_selector)
            features = [f.text.strip() for f in feature_els if f.text.strip()]
        except: pass

        data = {
            "name": get_text(name_selectors),
            "price": get_text(price_selectors),
            "rating": get_text(rating_selectors),
            "features": features,
            "reviews": [],
            "url": url
        }

        # 2. Find "All Reviews" Link
        all_reviews_url = None
        try:
            # Finds <a> containing "All" and "reviews" (e.g. "All 1032 reviews")
            link_element = driver.find_element(By.XPATH, "//a[contains(., 'All') and contains(., 'reviews')]")
            all_reviews_url = link_element.get_attribute("href")
            print(f"[Scraper] Found All Reviews Link: {all_reviews_url}")
        except:
            print("[Scraper] Scraping visible reviews only.")

        if all_reviews_url:
            driver.get(all_reviews_url)
            time.sleep(2)

        # 3. Pagination Loop
        reviews_collected = []
        for page in range(max_reviews_pages):
            print(f"   -> Scraping page {page + 1}...")
            
            # Expand Read More
            try:
                driver.execute_script("document.querySelectorAll('.b4x-fr').forEach(b => b.click())")
                time.sleep(1)
            except: pass

            # Selectors (Updated based on your screenshot)
            # Priority 1: Body Text (div.ZmyHeo > div)
            # Priority 2: Old Body Text (div.t-ZTKy > div)
            review_block_selectors = ["div.ZmyHeo > div", "div.t-ZTKy > div", ".z9E0IG"]
            
            blocks = []
            for sel in review_block_selectors:
                blocks = driver.find_elements(By.CSS_SELECTOR, sel)
                if blocks: break
            
            page_reviews = []
            for b in blocks:
                txt = b.text.replace("READ MORE", "").strip()
                if len(txt) > 5:
                    page_reviews.append(txt)
            
            reviews_collected.extend(page_reviews)
            
            # Click Next
            try:
                next_btn = driver.find_element(By.XPATH, "//a[span[contains(text(), 'Next')]]")
                driver.get(next_btn.get_attribute("href"))
                time.sleep(2)
            except:
                print("   -> End of reviews.")
                break

        data["reviews"] = reviews_collected
        
        with open(CURRENT_PRODUCT_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print(f"[Scraper] Finished. Total reviews: {len(reviews_collected)}")

    finally:
        try: driver.quit()
        except: pass

# --- MAIN ---
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["listing", "product"], required=True)
    parser.add_argument("--query", type=str)
    parser.add_argument("--url", type=str)
    parser.add_argument("--max", type=int, default=10)
    parser.add_argument("--pages", type=int, default=5)
    
    args = parser.parse_args()

    if args.mode == "listing":
        if not args.query: print("Error: --query required")
        else: scrape_listing(args.query, args.max)
    elif args.mode == "product":
        if not args.url: print("Error: --url required")
        else: scrape_single_product(args.url, max_reviews_pages=args.pages)