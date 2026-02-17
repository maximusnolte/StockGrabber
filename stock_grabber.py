import random
from time import sleep
from datetime import datetime
import pandas as pd
import requests
import re as regex
from pathlib import Path
from colorama import Fore, Style, init

#url_history = (f"https://component-api.wertpapiere.ing.de/api/v1/charts"
            #f"/charttooldata/"
            #f"{ISIN}?timeRange=Maximum&exchangeId=2779&exchangeCode=TGT"
            #f"&currencyId=814")

headers = {
    # Diese Header sind oft hilfreich, weil manche Backends auf "Browser-ähnliche" Requests bestehen
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    "Origin": "https://wertpapiere.ing.de",
    "Referer": "https://wertpapiere.ing.de/",
}

def random_sleep(min_seconds=1, max_seconds=3):
    """Fügt eine zufällige Pause zwischen den Requests ein, um die Serverlast zu reduzieren."""
    sleep_time = random.uniform(min_seconds, max_seconds)
    print(f"Sleeping for {sleep_time:.2f} seconds...", end=" ")
    sleep(sleep_time)
    print(Fore.GREEN +"     ...Done" + Fore.RESET)

def fetch_data(url):
    try:
        print(f"{Fore.YELLOW}Fetching data from {url}...{Fore.RESET}", end=" ")
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()  # Überprüft, ob der Request erfolgreich war
        print(Fore.GREEN +"     ...Done" + Fore.RESET)
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"Fehler beim Abrufen der Daten: {e}")
        return None

def charttooldata_to_df(chart_json):
    print("Converting chart data to DataFrame...", end=" ")
    inst = chart_json["instruments"][0]
    df = pd.DataFrame(inst["data"], columns=inst["keys"])
    df["x"] = pd.to_datetime(df["x"], unit="ms")
    df = df.rename(columns={"x": "date"})
    print(Fore.GREEN +"     ...Done" + Fore.RESET)
    return df.set_index("date")

def find_isin_in_url(url):
    match = regex.search(r'\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b', url)
    return match.group(0) if match else None

def find_time_range_in_url(url):
    match = regex.search(r'timeRange=([A-Za-z]+)', url)
    return match.group(0) if match else None

def check_available_data(isin, prefixes, save_folder):
    print(f"Checking if data for ISIN {Fore.CYAN}{isin}{Fore.RESET} is available in folder: "
          f"'{save_folder}' "
          f"...")

    needed_data = []

    for prefix in prefixes:
        filepath = Path(f"{save_folder}/{isin}_{prefix}.csv")
        if not filepath.exists():
            print(Fore.GREEN +f"        ...Done ->Die Datei '{filepath}' "
                                      f"ist nicht vorhanden."+Fore.RESET)
            needed_data.append(prefix)
        else:
            print(f"Die Datei '{filepath}' ist bereits vorhanden.")
            modified_time = filepath.stat().st_mtime
            modified_time = datetime.fromtimestamp(modified_time)
            print(f"Die Datei wurde zuletzt am {modified_time} geändert.")
            if datetime.now() - modified_time < pd.Timedelta(days=1):
                print(Fore.GREEN +"     ...Done ->Die Datei ist "
                                          "aktuell. Kein Abruf notwendig." + Fore.RESET)
            else:
                print(Fore.GREEN +"     ...Done ->Die Datei ist "
                                          "veraltet." + Fore.RESET)
                needed_data.append(prefix)
    return needed_data

def check_available_history_data(isin, time_range, save_folder):
    print(f"Checking {Fore.CYAN}{isin}{Fore.RESET} in {time_range} in folder: "
          f"'{save_folder}' "
          f"...")
    filepath = Path(f"{save_folder}/{isin}_{time_range}_history.csv")
    if filepath.exists():
        print(f"Die Historie {time_range}ist bereits vorhanden.")
        modified_time = filepath.stat().st_mtime
        modified_time = datetime.fromtimestamp(modified_time)
        if datetime.now() - modified_time < pd.Timedelta(days=1):
            print(Fore.GREEN +"     ...Done ->Die Historie ist "
                                      "aktuell. Kein Abruf notwendig." + Fore.RESET)
            return True
        else:
            print(Fore.GREEN +"     ...Done ->Die Historie ist "
                                      "veraltet." + Fore.RESET)
            return False
    else:
        print(Fore.GREEN +f"        ...Done ->Die Historie für ISIN "
                                  f"{isin} ist nicht vorhanden."+Fore.RESET)
        return False

def fetch_and_save_history(url_history, save_folder):
    save_dir = Path(save_folder)
    if not save_dir.exists():
        print(f"Der Ordner '{save_folder}' existiert nicht. Erstelle Ordner...")
        save_dir.mkdir(parents=True, exist_ok=True)
        print(Fore.GREEN +"     ...Done"
              + Fore.RESET)
    isin = find_isin_in_url(url_history)
    time_range = find_time_range_in_url(url_history)
    check_data = check_available_history_data(isin, time_range, save_folder)
    if not check_data:
        history = fetch_data(url_history)
        if history is not None:
            history_df = charttooldata_to_df(history)
            print(f"Saving history for ISIN {Fore.CYAN}{isin}{Fore.RESET}"
                  f"and time range {time_range} to {save_folder}...", end=" ")
            history_df.to_csv(f"{save_folder}/{isin}_{time_range}_history.csv")
            print(Fore.GREEN+"     ...Done" + Fore.RESET)
            return True
        else:
            raise ValueError("Keine Daten zum Speichern verfügbar.")
    else:
        return False

def build_history_url(isin, time_range):
    return (f"https://component-api.wertpapiere.ing.de/api/v1/charts"
            f"/charttooldata/"
            f"{isin}?timeRange={time_range}&exchangeId=2779&exchangeCode=TGT"
            f"&currencyId=814")

def grab_all_historys(isin, time_ranges, save_folder, random_sleep_min, random_sleep_max):
    fetched = False
    for time_range in time_ranges:
        url = build_history_url(isin, time_range)
        result = fetch_and_save_history(url, save_folder)
        if result:
            random_sleep(random_sleep_min, random_sleep_max)
            fetched = True
    if fetched:
        return False
    else:
        print(f"Alle Historien für ISIN {Fore.CYAN}{isin}{Fore.RESET} sind bereits vorhanden und aktuell. Kein Abruf notwendig.")
        return True

def build_data_url(isin, prefix):
    return f"https://component-api.wertpapiere.ing.de/api/v1/share-ng/{prefix}/{isin}"

def fetch_multiple_data(isin, prefixes, random_sleep_min, random_sleep_max):
    data = []
    for prefix in prefixes:
        url = build_data_url(isin, prefix)
        print(f"{Fore.YELLOW}Fetching data from {url} with prefix {prefix}.."
              f".{Fore.RESET}")
        data.append(fetch_data(url))
        if data is not None:
            print(f"Data fetched successfully from {url}.")
        random_sleep(random_sleep_min, random_sleep_max)
    print(f"All data fetched successfully for {isin}.")
    return data

def save_multiple_data(isin, data, save_folder, file_prefixes):
    print(f"Saving data from {Fore.CYAN}{isin}{Fore.RESET} to {save_folder} "
          f"with prefixes {file_prefixes}...")
    save_dir = Path(save_folder)
    if not save_dir.exists():
        print(f"{Fore.YELLOW}Der Ordner '{save_folder}' existiert nicht. Erstelle" 
        f"Ordner...{Fore.RESET}")
        save_dir.mkdir(parents=True, exist_ok=True)
        print(Fore.GREEN +"     ...Done"
              + Fore.RESET)
    for entry, file_prefix in zip(data, file_prefixes):
        if entry is None:
            continue

        df = pd.DataFrame([entry])
        file_path = save_dir / f"{isin}_{file_prefix}.csv"
        df.to_csv(file_path, index=False)

def grab_all_data(isin, save_folder, file_prefixes, random_sleep_min, random_sleep_max):
    result = check_available_data(isin, file_prefixes, save_folder)
    if result == file_prefixes:
        print(f"Alle Daten für ISIN {Fore.CYAN}{isin}{Fore.RESET} sind nicht vorhanden. Abruf aller Daten notwendig.")
        data = fetch_multiple_data(isin, file_prefixes, random_sleep_min,
                                              random_sleep_max)
        save_multiple_data(isin, data, save_folder, file_prefixes)
        return False
    elif not result:
        print(f"Alle Daten für ISIN {Fore.CYAN}{isin}{Fore.RESET} sind bereits vorhanden und aktuell. Kein Abruf notwendig.")
        return True
    else:
        for prefix in result:
            print(f"Die Daten mit Präfix '{prefix}' für ISIN {Fore.CYAN}{isin}{Fore.RESET} sind nicht vorhanden oder veraltet. Abruf notwendig.")
            url = build_data_url(isin, prefix)
            data = fetch_data(url)
            if data is not None:
                data = [data]
                print(f"Data fetched successfully from {url}.")
                save_multiple_data(isin, [data], save_folder, [prefix])
            random_sleep(random_sleep_min, random_sleep_max)
        return False


def grab_multiple_isin(isins, time_ranges, save_folder, file_prefixes, random_sleep_min, random_sleep_max):
    data_fetched = []
    for isin in isins:
        print(f"\n{Fore.LIGHTBLUE_EX}--------Processing ISIN {Fore.CYAN}{isin
        }{Fore.LIGHTBLUE_EX}--------{Fore.RESET}")
        folder = f"{save_folder}/{isin}"
        result1 = grab_all_data(isin, folder, file_prefixes, random_sleep_min,
                       random_sleep_max)
        result2 = grab_all_historys(isin, time_ranges, folder,
                                   random_sleep_min,
                           random_sleep_max)

        if result1 and result2:
            print(f"-----No new data for ISIN {Fore.CYAN}{isin}{Fore.RESET}. Skipping to next ISIN.-----")
        else:
            data_fetched.append(isin)
            print(f"-----Data fetched for ISIN {Fore.CYAN}{isin}{Fore.RESET}.-----")
            random_sleep(random_sleep_min*2, random_sleep_max*2)
    if data_fetched:
        print(f"\n{Fore.LIGHTYELLOW_EX}-----Data was fetched for the following "
              f"ISINs:{Fore.CYAN}{', '.join(data_fetched)}"
              f"{Fore.LIGHTYELLOW_EX}-----{Fore.RESET}")
    else:
        print(f"\n{Fore.LIGHTGREEN_EX}-----No new data was fetched for any "
              f"ISIN. All data is already up to date.----- {Fore.RESET}")




if __name__ == "__main__":
    init()

    ISINS = ["US67066G1040","DE0006048408", "DE0007164600", "US64110L1061", "CH0038863350"]


    TIME_RANGES = ["Intraday", "OneWeek", "OneMonth", "OneYear", "FiveYears",
                   "Maximum"]

    FILE_PREFIXES = ["keyfigures", "analysis"]

    SLEEP_DELAYS = (1, 3)

    SAVE_FOLDER = "data"

    grab_multiple_isin(ISINS, TIME_RANGES, SAVE_FOLDER, FILE_PREFIXES,
                       SLEEP_DELAYS[0], SLEEP_DELAYS[1])