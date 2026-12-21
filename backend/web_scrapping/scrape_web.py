try:
    from .scrapper import scrape_from_web, validate_url
    from .storage import is_url_scraped, store_scraped_data
except ImportError:
    from scrapper import scrape_from_web, validate_url
    from storage import is_url_scraped, store_scraped_data


def main():
    try:
        url = input("Enter the URL of the webpage: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nInput cancelled.")
        return

    try:
        if not validate_url(url):
            raise ValueError("Invalid URL provided.")

        # Check for previously scraped URLs
        if is_url_scraped(url):
            print("This webpage has already been scraped.")
            return

        print(f"Scraping: {url}")

        # Retrieve webpage
        scraped_data = scrape_from_web(url)

        # Store webpage
        store_scraped_data(url, scraped_data)

        print("Webpage scraped and stored successfully.")

    except (ValueError, ConnectionError, RuntimeError, OSError) as error:
        print(f"Error: {error}")


if __name__ == "__main__":
    main()