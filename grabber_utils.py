"""Utility functions for the project."""
from time import sleep
from random import uniform
import logging
from rich.logging import RichHandler
import requests

def __init__():
    setup_logging()

def setup_logging() -> None:
    """Setup logging for the project.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(rich_tracebacks=True)],
        force=True,
    )

def random_sleep(min_seconds: float, max_seconds: float) -> None:
    """Sleep for a random amount of time between min_seconds and max_seconds.
    Args:
        min_seconds (int): Minimum number of seconds to sleep.
        max_seconds (int): Maximum number of seconds to sleep.
    """
    logger = logging.getLogger(__name__)
    sleep_time = round(uniform(min_seconds, max_seconds),2)
    logger.info("Sleeping for %s seconds...", sleep_time)
    sleep(sleep_time)

def _expand_isin(value: str) -> str:
    """Expand ISIN chars to digits: A->10, ..., Z->35."""
    expanded = ""
    for char in value:
        if char.isdigit():
            expanded += char
        else:
            expanded += str(ord(char) - ord("A") + 10)
    return expanded


def _luhn_mod_10(number: str) -> int:
    """Return the Luhn mod-10 checksum remainder for a numeric string."""
    total = 0
    parity = len(number) % 2
    for index, char in enumerate(number):
        digit = int(char)
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10


def calculate_isin_check_digit(isin_base: str) -> int:
    """Calculate the ISIN check digit (ISO 6166, based on Luhn).
    Args:
        isin_base (str): The first 11 characters of an ISIN.
    Returns:
        int: The calculated check digit.
    Raises:
        ValueError: If the input is not exactly 11 alphanumeric characters.
    """
    value = isin_base.strip().upper()
    if len(value) != 11 or not value.isalnum():
        raise ValueError("ISIN base must be 11 alphanumeric characters.")

    expanded_base = _expand_isin(value)
    for check_digit in range(10):
        if _luhn_mod_10(expanded_base + str(check_digit)) == 0:
            return check_digit

    # Defensive fallback; mathematically one check digit must always exist.
    raise ValueError("Unable to calculate ISIN check digit.")


def check_isin(isin: str) -> bool:
    """Validate an ISIN by checking its check digit.
    Args:
        isin (str): The ISIN to validate.
    Returns:
        bool: True if the ISIN is valid, False otherwise.
    """
    logger = logging.getLogger(__name__)
    value = isin.strip().upper()
    logger.info("Checking ISIN for %s...", value)

    if len(value) != 12 or not value.isalnum():
        logger.error("ISIN %s is invalid. Expected 12 alphanumeric characters.", value)
        return False

    expected = value[-1]
    if not expected.isdigit():
        logger.error("ISIN %s is invalid. Last character must be a digit.", value)
        return False

    try:
        calculated = calculate_isin_check_digit(value[:-1])
    except ValueError as error:
        logger.error("ISIN %s is invalid. %s", value, error)
        return False

    result = calculated == int(expected)
    if result:
        logger.info("ISIN %s is valid.", value)
    else:
        logger.error(
            "ISIN %s is invalid. Expected check digit: %s, Calculated check digit: %s.",
            value,
            expected,
            calculated,
        )
    return result


def fetch_data(url : str):
    """Fetch data from the given URL with appropriate headers and error handling.
    Args:        url (str): The URL to fetch data from.
    Returns:     dict: The JSON response from the URL, or None if an error occurred.
    """
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Origin": "https://wertpapiere.ing.de",
        "Referer": "https://wertpapiere.ing.de/",
    }
    logger = logging.getLogger(__name__)
    try:
        logger.info("Fetching data from %s...", url)
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()
        logger.info("...Done")
        return response.json()
    except requests.exceptions.RequestException as e:
        logger.error("...Error: %s", e)
        return None

def build_data_url(isin : str, prefix : str):
    """Build the URL for fetching data based on ISIN and prefix.
    Args:       isin (str): The ISIN of the stock.
            prefix (str): The data type prefix (e.g., "keyfigures",
            "analysis").
    Returns:    str: The constructed URL for fetching the data.
    """
    return f"https://component-api.wertpapiere.ing.de/api/v1/share-ng/{prefix}/{isin}"

def build_history_url(isin: str, time_range: str):
    """Build the URL for fetching historical data based on ISIN and time range.
    Args:       isin (str): The ISIN of the stock.
                time_range (str): The time range for the historical data
    Returns:    str: The constructed URL for fetching the historical data.
    """
    return (f"https://component-api.wertpapiere.ing.de/api/v1/charts"
            f"/charttooldata/"
            f"{isin}?timeRange={time_range}&exchangeId=2779&exchangeCode=TGT"
            f"&currencyId=814")


if __name__ == '__main__':
    # Example usage
    setup_logging()
    random_sleep(1,3)
    check_isin("US0378331005")  # Example ISIN for Apple Inc.
    URL = build_data_url("US0378331005", "keyfigures")
    fetch_data(URL)
