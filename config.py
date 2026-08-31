import os

from dotenv import load_dotenv


# Load variables from .env
load_dotenv()


GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
GOOGLE_CX = os.getenv("GOOGLE_CX")


def validate_config():
    """
    Check whether the required Google API configuration exists.
    """

    if not GOOGLE_API_KEY:
        raise ValueError(
            "GOOGLE_API_KEY is missing. Add it to your .env file."
        )

    if not GOOGLE_CX:
        raise ValueError(
            "GOOGLE_CX is missing. Add it to your .env file."
        )