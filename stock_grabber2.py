"""Stock Grabber 2 – DB-gestützter Fetch-Layer.

Stellt Funktionen bereit, die prüfen ob Daten für eine ISIN aktuell sind,
und bei Bedarf neue Daten abrufen und in der Datenbank speichern.
"""

from datetime import datetime, timedelta, timezone
import logging

from grabber_utils import (
    check_isin,
    fetch_data,
    build_data_url,
    build_history_url,
    random_sleep,
    setup_logging,
)
from sql_conncetion import (
    add_stock,
    add_keyfigures,
    add_analysis,
    add_history_bulk,
    get_last_updated,
)

logger = logging.getLogger(__name__)

TIME_RANGES = ["Intraday", "OneWeek", "OneMonth", "OneYear", "FiveYears", "Maximum"]


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def is_data_outdated(isin: str, table: str, max_age_days: int = 1) -> bool:
    """Prüft ob der letzte Update einer ISIN in der angegebenen Tabelle älter als max_age_days ist.

    Args:
        isin (str):          Gueltige ISIN.
        table (str):         Tabellenname – 'stocks', 'keyfigures', 'analysis' oder 'history'.
        max_age_days (int):  Maximales Alter in Tagen (Standard: 1).

    Returns:
        bool: True  -> Daten sind veraltet oder nicht vorhanden (Update notwendig).
              False -> Daten sind aktuell.
    """
    last_updated = get_last_updated(isin, table)

    if last_updated is None:
        logger.info("[%s] Kein Eintrag in '%s' -> Update notwendig.", isin, table)
        return True

    age = datetime.now(timezone.utc).replace(tzinfo=None) - last_updated
    outdated = age > timedelta(days=max_age_days)

    if outdated:
        logger.info("[%s] '%s' veraltet (Stand: %s, Alter: %s).", isin, table, last_updated, age)
    else:
        logger.info("[%s] '%s' aktuell (Stand: %s, Alter: %s).", isin, table, last_updated, age)

    return outdated


def _parse_keyfigures(isin: str, data: dict) -> dict:
    """Extrahiert relevante Felder aus der keyfigures-API-Antwort."""
    return {
        'currency_sign':        data.get('currencySign'),
        'dividend_yield':       data.get('dividendYield'),
        'dividend_per_share':   data.get('dividendPerShare'),
        'price_earnings_ratio': data.get('priceEarningsRatio'),
        'market_capitalisation': data.get('marketCapitalisation'),
        'fifty_two_week_low':   data.get('fiftyTwoWeekLow'),
        'fifty_two_week_high':  data.get('fiftyTwoWeekHigh'),
    }


def _parse_analysis(isin: str, data: dict) -> dict:
    """Extrahiert relevante Felder aus der analysis-API-Antwort."""
    return {
        'average_price': data.get('averagePrice'),
        'currency':      data.get('currency'),
        'potential':     data.get('potential'),
        'positive':      str(data.get('positive', '')),
        'neutral':       str(data.get('neutral', '')),
        'negative':      str(data.get('negative', '')),
    }


def _parse_history(data: dict) -> list[tuple]:
    """Wandelt die charttooldata-API-Antwort in (datetime, float)-Tupel um."""
    try:
        inst = data['instruments'][0]
        keys = inst['keys']
        x_idx = keys.index('x')
        y_idx = keys.index('y')
        result = []
        for point in inst['data']:
            ts = datetime.fromtimestamp(point[x_idx] / 1000, tz=timezone.utc).replace(tzinfo=None)
            result.append((ts, float(point[y_idx])))
        return result
    except (KeyError, IndexError, ValueError) as e:
        logger.error("Fehler beim Parsen der History-Daten: %s", e)
        return []


# ---------------------------------------------------------------------------
# Kern-Funktion
# ---------------------------------------------------------------------------

def sync_isin(
    isin: str,
    time_ranges: list[str] = None,
    max_age_days: int = 1,
    sleep_min: float = 1.0,
    sleep_max: float = 3.0,
) -> None:
    """Prüft ob die Daten einer ISIN aktuell sind und ruft bei Bedarf neue ab.

    Ablauf:
      1. ISIN validieren.
      2. Stock-Eintrag anlegen falls nicht vorhanden.
      3. keyfigures  abrufen falls veraltet/fehlend.
      4. analysis    abrufen falls veraltet/fehlend.
      5. history     abrufen je time_range falls veraltet/fehlend.
      Zwischen jedem Netzwerk-Request wird ein zufälliger Sleep eingebaut.

    Args:
        isin (str):             Gueltige ISIN.
        time_ranges (list[str]):Zu prüfende Zeitbereiche (Standard: alle 6).
        max_age_days (int):     Maximales Datenalter in Tagen (Standard: 1).
        sleep_min (float):      Minimale Pause zwischen Requests in Sekunden.
        sleep_max (float):      Maximale Pause zwischen Requests in Sekunden.
    """
    if not check_isin(isin):
        logger.error("Ungueltige ISIN: %s – Abbruch.", isin)
        return

    isin = isin.strip().upper()

    if time_ranges is None:
        time_ranges = TIME_RANGES

    logger.info("=== Sync gestartet fuer %s ===", isin)

    # 1. Stock-Eintrag sicherstellen
    add_stock(isin)

    # 2. KeyFigures
    if is_data_outdated(isin, 'keyfigures', max_age_days):
        logger.info("[%s] Rufe keyfigures ab...", isin)
        raw = fetch_data(build_data_url(isin, 'keyfigures'))
        if raw:
            fields = _parse_keyfigures(isin, raw)
            add_keyfigures(isin, **fields)
            logger.info("[%s] keyfigures gespeichert.", isin)
        else:
            logger.warning("[%s] Keine keyfigures-Daten erhalten.", isin)
        random_sleep(sleep_min, sleep_max)

    # 3. Analysis
    if is_data_outdated(isin, 'analysis', max_age_days):
        logger.info("[%s] Rufe analysis ab...", isin)
        raw = fetch_data(build_data_url(isin, 'analysis'))
        if raw:
            fields = _parse_analysis(isin, raw)
            add_analysis(isin, **fields)
            logger.info("[%s] analysis gespeichert.", isin)
        else:
            logger.warning("[%s] Keine analysis-Daten erhalten.", isin)
        random_sleep(sleep_min, sleep_max)

    # 4. History je time_range
    for time_range in time_ranges:
        if is_data_outdated(isin, 'history', max_age_days):
            logger.info("[%s] Rufe history ab (timeRange=%s)...", isin, time_range)
            raw = fetch_data(build_history_url(isin, time_range))
            if raw:
                entries = _parse_history(raw)
                if entries:
                    add_history_bulk(isin, time_range, entries)
                    logger.info("[%s] %d History-Punkte fuer %s gespeichert.", isin, len(entries), time_range)
                else:
                    logger.warning("[%s] Keine History-Punkte fuer %s erhalten.", isin, time_range)
            else:
                logger.warning("[%s] Keine History-Daten erhalten (timeRange=%s).", isin, time_range)
            random_sleep(sleep_min, sleep_max)
        else:
            logger.info("[%s] History '%s' ist aktuell – kein Abruf.", isin, time_range)

    logger.info("=== Sync abgeschlossen fuer %s ===", isin)


# ---------------------------------------------------------------------------
# Multi-ISIN-Helfer
# ---------------------------------------------------------------------------

def sync_multiple_isins(
    isins: list[str],
    time_ranges: list[str] = None,
    max_age_days: int = 1,
    sleep_min: float = 1.0,
    sleep_max: float = 3.0,
) -> None:
    """Synchronisiert mehrere ISINs nacheinander.

    Args:
        isins (list[str]):      Liste gültiger ISINs.
        time_ranges (list[str]):Zu pruefende Zeitbereiche.
        max_age_days (int):     Maximales Datenalter in Tagen.
        sleep_min (float):      Minimale Pause zwischen ISINs in Sekunden.
        sleep_max (float):      Maximale Pause zwischen ISINs in Sekunden.
    """
    for i, isin in enumerate(isins):
        logger.info("--- [%d/%d] Verarbeite %s ---", i + 1, len(isins), isin)
        sync_isin(isin, time_ranges=time_ranges, max_age_days=max_age_days,
                  sleep_min=sleep_min, sleep_max=sleep_max)
        if i < len(isins) - 1:
            random_sleep(sleep_min * 2, sleep_max * 2)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    setup_logging()

    ISINS = [
        "US67066G1040",
        "DE0006048408",
        "DE0007164600",
        "US64110L1061",
        "CH0038863350",
    ]

    sync_multiple_isins(ISINS, max_age_days=1, sleep_min=1, sleep_max=3)

