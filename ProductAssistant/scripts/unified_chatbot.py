import json
import subprocess
import sys
from pathlib import Path

# Config
ROOT_DIR = Path(__file__).resolve().parent.parent
SCRAPER_SCRIPT = ROOT_DIR / "scripts" / "universal_scraper.py"
PRODUCTS_FILE = ROOT_DIR / "data" / "products_list.json"
CURRENT_PRODUCT_FILE = ROOT_DIR / "data" / "current_product_reviews.json"
OLLAMA_MODEL = "mistral"

def refine_search_query(user_input):
    """
    Uses Ollama to convert loose user input into a strict Flipkart search string.
    Prioritizes: Brand > Product Category > specific Price constraints.
    """
    print(f"\n🧠 Optimizing query for: '{user_input}'...")
    
    prompt = f"""
    You are a search query optimizer. Convert the user's raw input into a concise Flipkart search string.
    
    Rules:
    1. Prioritize BRAND names (e.g. Dell, Samsung).
    2. Identify the ITEM category (e.g. Laptop, Shoes).
    3. Format PRICE constraints (e.g. 'under 50000').
    4. Remove conversational filler ("I want", "please", "show me").
    5. Output ONLY the final search string.
    
    User Input: "{user_input}"
    Optimized Search String:
    """
    
    try:
        result = subprocess.run(
            ["ollama", "run", OLLAMA_MODEL, prompt],
            capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        optimized = result.stdout.strip()
        # Safety check: if LLM fails, return original
        if len(optimized) > 60 or "Here is" in optimized: return user_input
        return optimized
    except:
        return user_input

def call_ollama_summary(product_data):
    """Generates a summary using Ollama."""
    name = product_data.get('name')
    price = product_data.get('price')
    rating = product_data.get('rating')
    reviews = "\n".join([f"- {r}" for r in product_data.get('reviews', [])])
    
    prompt = f"""
    Write a SINGLE concise paragraph summary (4-5 lines) based on these details.
    Highlight the general sentiment and specific Pros/Cons found in the reviews.
    
    Product: {name}
    Price: {price}
    Rating: {rating}
    
    User Reviews:
    {reviews}
    
    Summary:
    """
    
    print("\n🤖 Generating AI Summary...")
    try:
        result = subprocess.run(
            ["ollama", "run", OLLAMA_MODEL, prompt],
            capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        return result.stdout.strip()
    except Exception as e:
        return f"AI Error: {e}"

def main():
    print("\n🛒 === Flipkart Interactive Assistant === 🛒")
    
    # 1. GET RAW INPUT
    raw_query = input("What are you looking for? (e.g. 'best gaming laptop under 60k'): ").strip()
    if not raw_query: return

    # 2. OPTIMIZE QUERY
    # This ensures we search for 'Dell Laptop under 50000' instead of 'cheap laptop'
    optimized_query = refine_search_query(raw_query)
    
    # 3. RUN SCRAPER (LISTING MODE)
    subprocess.run([
        sys.executable, str(SCRAPER_SCRIPT), 
        "--mode", "listing", 
        "--query", optimized_query, 
        "--max", "10"
    ])

    if not PRODUCTS_FILE.exists():
        print("❌ No products found.")
        return

    with open(PRODUCTS_FILE, "r", encoding="utf-8") as f:
        products = json.load(f)

    if not products:
        print("❌ Scraper ran but returned 0 products.")
        return

    # 4. INTERACTIVE LOOP
    while True:
        print(f"\n--- Results for '{optimized_query}' ---")
        for i, p in enumerate(products, 1):
            print(f"{i}. {p['name'][:60]}... | {p['price']}")
        
        print("\nOptions:")
        print("  [Number] : Analyze product")
        print("  'exit'   : Quit")
        
        choice = input("Your choice: ").strip().lower()
        
        if choice == 'exit':
            print("👋 Bye!")
            break
            
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(products):
                selected = products[idx]
                print(f"\n🔍 Deep scraping: {selected['name'][:30]}...")
                
                # RUN SCRAPER (PRODUCT MODE)
                subprocess.run([
                    sys.executable, str(SCRAPER_SCRIPT), 
                    "--mode", "product", 
                    "--url", selected['url']
                ])
                
                # SHOW SUMMARY
                if CURRENT_PRODUCT_FILE.exists():
                    with open(CURRENT_PRODUCT_FILE, "r", encoding="utf-8") as f:
                        details = json.load(f)
                    
                    summary = call_ollama_summary(details)
                    print("\n" + "="*50)
                    print(f"📊 SUMMARY: {details['name']}")
                    print(f"💰 Price: {details['price']} | ⭐ Rating: {details['rating']}")
                    print("-" * 50)
                    print(summary)
                    print("="*50)
                    
                    input("\nPress Enter to choose another product...")
                else:
                    print("❌ Failed to get product details.")
            else:
                print("❌ Invalid number.")

if __name__ == "__main__":
    main()