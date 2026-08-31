import argparse
import hashlib
import logging
import re
from pathlib import Path
import requests
from ddgs import DDGS
from PIL import Image, UnidentifiedImageError


# ---------------------------------------------------------
# Logging configuration
# ---------------------------------------------------------

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

LOG_FILE = LOG_DIR / "image_downloader.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Google Image Downloader
# ---------------------------------------------------------

class ImageDownloader:
    """
    Downloads images using DDGS image search.

    DDGS performs image search without requiring a Google API key or CX.
    """

    def __init__(self, query, count, output):
        self.query = query.strip()
        self.count = count
        self.base_output = Path(output)

        # Create folder based on search keyword
        safe_query = self.sanitize_filename(self.query)

        self.output_dir = self.base_output / safe_query
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.downloaded_hashes = set()

    # -----------------------------------------------------
    # Utility functions
    # -----------------------------------------------------

    @staticmethod
    def sanitize_filename(text):
        """
        Convert a search keyword into a safe folder/file name.
        """

        text = text.strip().lower()

        # Replace spaces with underscores
        text = re.sub(r"\s+", "_", text)

        # Remove characters that are unsafe in filenames
        text = re.sub(r"[^a-zA-Z0-9_-]", "", text)

        return text or "images"

    def get_filename(self, index, extension=".jpg"):
        """
        Generate clean numbered filenames.
        """

        safe_query = self.sanitize_filename(self.query)

        if not extension.startswith("."):
            extension = "." + extension

        return self.output_dir / f"{safe_query}_{index}{extension}"

    # -----------------------------------------------------
    # Image search
    # -----------------------------------------------------

    def search_images(self):
        """
        Search for images using DDGS.

        Returns a list of direct image URLs.
        """

        logger.info(
            "Searching images | query=%s | requested=%d",
            self.query,
            self.count
        )

        image_urls = []

        try:
            # Ask for extra results because some image URLs may be
            # unavailable or invalid when we download them.
            max_results = max(self.count * 3, 10)

            results = DDGS().images(
                query=self.query,
                region="in-en",
                safesearch="moderate",
                max_results=max_results,
                backend="auto"
            )

            for item in results:
                image_url = item.get("image")

                if image_url and image_url not in image_urls:
                    image_urls.append(image_url)

                if len(image_urls) >= max_results:
                    break

            logger.info(
                "Image search returned %d image URLs.",
                len(image_urls)
            )

            return image_urls

        except Exception as error:
            logger.exception("Image search failed: %s", error)
            raise RuntimeError(f"Image search failed: {error}") from error

    # -----------------------------------------------------
    # Image validation
    # -----------------------------------------------------

    @staticmethod
    def calculate_hash(image_data):
        """
        Calculate SHA-256 hash of image bytes.

        Used to detect duplicate images.
        """

        return hashlib.sha256(image_data).hexdigest()

    @staticmethod
    def is_valid_image(image_data):
        """
        Check whether downloaded bytes represent a valid image.
        """

        try:
            from io import BytesIO

            image = Image.open(BytesIO(image_data))

            # Verify image integrity
            image.verify()

            return True

        except (UnidentifiedImageError, OSError):

            return False

    # -----------------------------------------------------
    # Download individual image
    # -----------------------------------------------------

    def download_image(self, url, index):
        """
        Download and validate one image.
        """

        logger.info(
            "Download attempt | #%d | %s",
            index,
            url
        )

        try:
            response = requests.get(
                url,
                timeout=15,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 "
                        "(Macintosh; Intel Mac OS X) "
                        "AppleWebKit/537.36 "
                        "Chrome/151 Safari/537.36"
                    )
                }
            )

            response.raise_for_status()

            image_data = response.content

            if not image_data:
                logger.warning(
                    "Skipped empty response | %s",
                    url
                )
                return False

            # Validate image
            if not self.is_valid_image(image_data):
                logger.warning(
                    "Skipped corrupted/invalid image | %s",
                    url
                )
                return False

            # Detect duplicate image content
            image_hash = self.calculate_hash(image_data)

            if image_hash in self.downloaded_hashes:
                logger.info(
                    "Skipped duplicate image | %s",
                    url
                )
                return False

            self.downloaded_hashes.add(image_hash)

            # Determine extension
            extension = self.get_extension(response)

            file_path = self.get_filename(
                index,
                extension
            )

            with open(file_path, "wb") as file:
                file.write(image_data)

            logger.info(
                "Download successful | %s",
                file_path
            )

            return True

        except requests.exceptions.Timeout:

            logger.error(
                "Download timeout | %s",
                url
            )

        except requests.exceptions.RequestException as error:

            logger.error(
                "Network error | %s | %s",
                url,
                error
            )

        except OSError as error:

            logger.error(
                "File system error | %s | %s",
                url,
                error
            )

        return False

    @staticmethod
    def get_extension(response):
        """
        Determine a reasonable image extension.
        """

        content_type = response.headers.get(
            "Content-Type",
            ""
        ).lower()

        extension_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "image/bmp": ".bmp"
        }

        for mime_type, extension in extension_map.items():

            if mime_type in content_type:
                return extension

        # Default extension
        return ".jpg"

    # -----------------------------------------------------
    # Image download process
    # -----------------------------------------------------

    def download_images(self):
        """
        Search for images and download the returned images.
        """

        urls = self.search_images()

        if not urls:
            raise RuntimeError(
                "Google API returned no image URLs."
            )

        successful = 0

        for url in urls:

            if successful >= self.count:
                break

            if self.download_image(
                url,
                successful + 1
            ):
                successful += 1

        logger.info(
            "Image download completed | successful=%d | requested=%d",
            successful,
            self.count
        )

        return successful

    # -----------------------------------------------------
    # Main workflow
    # -----------------------------------------------------

    def run(self):
        """
        Execute the complete download workflow.
        """

        if not self.query:
            raise ValueError("Search keyword cannot be empty.")

        if self.count <= 0:
            raise ValueError("Image count must be greater than zero.")

        logger.info(
            "Starting Image Downloader | query=%s | count=%d",
            self.query,
            self.count
        )

        try:
            successful = self.download_images()

            if successful < self.count:
                logger.warning(
                    "Downloaded only %d/%d requested images.",
                    successful,
                    self.count
                )
            else:
                logger.info(
                    "All requested images downloaded successfully."
                )

        except Exception as error:
            logger.exception("Image downloader failed: %s", error)

        logger.info("Image Downloader finished.")


# ---------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------

def parse_arguments():
    """
    Parse command-line arguments.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Download images using DDGS image search."
        )
    )

    parser.add_argument(
        "--query",
        required=True,
        help="Search keyword, e.g. sunset"
    )

    parser.add_argument(
        "--count",
        type=int,
        required=True,
        help="Number of images to download"
    )

    parser.add_argument(
        "--output",
        default="./downloads",
        help="Output directory"
    )

    return parser.parse_args()


def main():
    """
    Application entry point.
    """

    args = parse_arguments()

    try:
        downloader = ImageDownloader(
            query=args.query,
            count=args.count,
            output=args.output
        )

        downloader.run()

        print(
            f"\nImages saved in: "
            f"{downloader.output_dir}"
        )

    except ValueError as error:

        logger.error(
            "Configuration/input error: %s",
            error
        )

        print(f"Error: {error}")

    except KeyboardInterrupt:

        logger.warning(
            "Download cancelled by user."
        )

        print("\nDownload cancelled.")

    except Exception as error:

        logger.exception(
            "Unexpected application error: %s",
            error
        )

        print(
            "An unexpected error occurred. "
            "Check logs/image_downloader.log"
        )


if __name__ == "__main__":
    main()