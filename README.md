# StockGrabber

![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-4479A1?style=flat&logo=postgresql&logoColor=white)
![CSV](https://img.shields.io/badge/Data-CSV-217346?style=flat&logo=microsoftexcel&logoColor=white)
![Status](https://img.shields.io/badge/Status-Archived%20%2F%20Test%20Project-grey?style=flat)

## Disclaimer

This repository was created purely for testing, experimentation, and learning purposes. It is not intended for production use, active maintenance, or real-world financial trading and analysis.

## Overview

StockGrabber is a Python-based prototype designed to fetch stock-related data, process it using utility functions, and persist it into a SQL database. Asset identification is backed by a local ISIN mapping file.

## Repository Structure

```text
.
├── App.py                 # Main application entry point
├── stock_grabber.py       # Primary data grabbing module
├── stock_grabber2.py      # Secondary / alternative grabbing implementation
├── grabber_utils.py       # Helper and utility functions
├── sql_conncetion.py      # Database connection and query handling
├── data/
│   └── isin_db.csv        # Local CSV mapping for ISIN identifiers
└── README.md
```

## Tech Stack

- **Language:** Python
- **Database:** SQL (managed via `sql_conncetion.py`)
- **Data Storage:** CSV (`data/isin_db.csv`)
- **IDE Configuration:** JetBrains PyCharm / IntelliJ (`.idea/` directory included)

## Files and Components

- **`App.py`**: Coordinates the execution flow between the grabber modules and the database layer.
- **`stock_grabber.py` / `stock_grabber2.py`**: Contain the core logic for retrieving stock data. Two separate scripts exist from iterative testing.
- **`grabber_utils.py`**: Shared helper routines supporting data retrieval and processing.
- **`sql_conncetion.py`**: Encapsulates SQL connection management and data persistence logic (note the intentional preservation of the filename typo).
- **`data/isin_db.csv`**: Lightweight CSV lookup table storing ISIN references.

## Note

Because this project was built as a test environment, no formal dependency manifest (such as `requirements.txt`), automated tests, or production hardening are included.
