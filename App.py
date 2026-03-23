import streamlit as st
import pandas as pd
import plotly.express as px
from pathlib import Path

# =========================
# Konfiguration
# =========================
TIME_RANGES = ["Intraday", "OneWeek", "OneMonth", "OneYear", "FiveYears", "Maximum"]
FILE_PREFIXES = ["keyfigures", "analysis"]

SAVE_FOLDER = "data"
ISIN_DB = f"{SAVE_FOLDER}/isin_db.csv"

DATA_DIR = Path(SAVE_FOLDER)
ISIN_DB_PATH = Path(ISIN_DB)

st.set_page_config(page_title="Stock Dashboard", layout="wide")


# =========================
# Helper
# =========================
@st.cache_data
def load_isin_db(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"ISIN-DB nicht gefunden: {path}")

    df = pd.read_csv(
        path,
        dtype={
            "ISIN": "string",
            "Company Name": "string",
            "Symbol": "string",
            "Sector": "string",
            "Industry": "string",
        }
    )

    # Leere Company Names sinnvoll ersetzen
    if "Company Name" not in df.columns:
        df["Company Name"] = pd.NA

    df["Display Name"] = df["Company Name"].fillna(df["ISIN"])
    return df


def get_history_path(isin: str, time_range: str) -> Path | None:
    folder = DATA_DIR / isin

    if not folder.exists():
        return None

    for file in folder.glob(f"*{time_range}*_history.csv"):
        return file

    return None


def get_data_path(isin: str, prefix: str) -> Path:
    return DATA_DIR / isin / f"{isin}_{prefix}.csv"


@st.cache_data
def load_history(isin: str, time_range: str) -> pd.DataFrame | None:
    path = get_history_path(isin, time_range)

    if not path.exists():
        return None

    df = pd.read_csv(path)

    # Falls date als normale Spalte vorhanden ist
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce")

    # Falls date als Index gespeichert wurde und als "Unnamed: 0" reinkommt
    elif "Unnamed: 0" in df.columns:
        df = df.rename(columns={"Unnamed: 0": "date"})
        df["date"] = pd.to_datetime(df["date"], errors="coerce")

    else:
        return None

    df = df.dropna(subset=["date"]).sort_values("date")

    return df


@st.cache_data
def load_single_csv(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path)


def render_info_cards(row: pd.Series):
    col1, col2, col3, col4 = st.columns(4)

    col1.metric("ISIN", row.get("ISIN", "—"))
    col2.metric("Symbol", row.get("Symbol", "—") if pd.notna(row.get("Symbol")) else "—")
    col3.metric("Sector", row.get("Sector", "—") if pd.notna(row.get("Sector")) else "—")
    col4.metric("Industry", row.get("Industry", "—") if pd.notna(row.get("Industry")) else "—")


def plot_history(df: pd.DataFrame, isin: str, company_name: str, time_range: str):
    # Deine Daten haben laut Screenshot vermutlich die Spalten: date, y
    y_column = None
    for candidate in ["y", "close", "price"]:
        if candidate in df.columns:
            y_column = candidate
            break

    if y_column is None:
        st.error("Keine geeignete Kurs-Spalte gefunden. Erwartet z. B. 'y', 'close' oder 'price'.")
        st.dataframe(df)
        return

    fig = px.line(
        df,
        x="date",
        y=y_column,
        title=f"{company_name} ({isin}) – {time_range}"
    )
    fig.update_layout(xaxis_title="Datum", yaxis_title="Wert")
    st.plotly_chart(fig, use_container_width=True)


def render_data_section(title: str, df: pd.DataFrame | None):
    st.subheader(title)

    if df is None or df.empty:
        st.info(f"Keine Daten für {title.lower()} gefunden.")
        return

    # Falls nur eine Zeile vorhanden ist, ist transponiert oft lesbarer
    if len(df) == 1:
        pretty_df = df.T.reset_index()
        pretty_df.columns = ["Feld", "Wert"]
        st.dataframe(pretty_df, use_container_width=True, hide_index=True)
    else:
        st.dataframe(df, use_container_width=True)


# =========================
# Daten laden
# =========================
try:
    isin_df = load_isin_db(ISIN_DB_PATH)
except Exception as e:
    st.error(f"Fehler beim Laden der ISIN-Datenbank: {e}")
    st.stop()

if isin_df.empty:
    st.warning("Die ISIN-Datenbank ist leer.")
    st.stop()


# =========================
# Header
# =========================
st.title("Aktien Dashboard")
st.caption("Auswahl über ISIN-Datenbank, Kursverlauf, Analysis und Key Figures")

# Session-State für Auswahl
if "selected_isin" not in st.session_state:
    st.session_state.selected_isin = str(isin_df.iloc[0]["ISIN"])


# =========================
# Sidebar / Auswahl
# =========================
st.sidebar.header("Einstellungen")

selected_time_range = st.sidebar.selectbox(
    "Time Range wählen",
    TIME_RANGES,
    index=TIME_RANGES.index("OneYear") if "OneYear" in TIME_RANGES else 0
)

search_term = st.sidebar.text_input("Aktie suchen", "")

filtered_df = isin_df.copy()
if search_term.strip():
    mask = (
        filtered_df["Display Name"].str.contains(search_term, case=False, na=False) |
        filtered_df["ISIN"].str.contains(search_term, case=False, na=False) |
        filtered_df["Symbol"].fillna("").str.contains(search_term, case=False, na=False)
    )
    filtered_df = filtered_df[mask]


# =========================
# Aktienbuttons
# =========================
st.subheader("Aktien auswählen")

if filtered_df.empty:
    st.warning("Keine Aktien zur Suche gefunden.")
else:
    cols_per_row = 4
    rows = [filtered_df.iloc[i:i + cols_per_row] for i in range(0, len(filtered_df), cols_per_row)]

    for row_chunk in rows:
        cols = st.columns(cols_per_row)
        for col, (_, stock_row) in zip(cols, row_chunk.iterrows()):
            company_name = stock_row["Display Name"]
            isin = stock_row["ISIN"]

            button_label = company_name
            if pd.notna(stock_row.get("Symbol")):
                button_label = f"{company_name}\n({stock_row['Symbol']})"

            if col.button(button_label, use_container_width=True):
                st.session_state.selected_isin = str(isin)


# =========================
# Ausgewählte Aktie
# =========================
selected_isin = st.session_state.selected_isin
selected_row = isin_df[isin_df["ISIN"] == selected_isin]

if selected_row.empty:
    st.error(f"Keine Daten für die ausgewählte ISIN gefunden: {selected_isin}")
    st.stop()

selected_row = selected_row.iloc[0]
company_name = selected_row["Display Name"]

st.divider()
st.header(f"{company_name}")
render_info_cards(selected_row)

# =========================
# History
# =========================
history_df = load_history(selected_isin, selected_time_range)

st.subheader("Kursverlauf")

if history_df is None or history_df.empty:
    st.warning(
        f"Keine History-Datei gefunden für {selected_isin} mit Time Range '{selected_time_range}'.\n"
        f"Erwarteter Pfad: {get_history_path(selected_isin, selected_time_range)}"
    )
else:
    plot_history(history_df, selected_isin, company_name, selected_time_range)

    with st.expander("Historische Rohdaten anzeigen"):
        st.dataframe(history_df, use_container_width=True)


# =========================
# Analysis
# =========================
analysis_df = load_single_csv(get_data_path(selected_isin, "analysis"))
render_data_section("Analysis", analysis_df)


# =========================
# Key Figures
# =========================
keyfigures_df = load_single_csv(get_data_path(selected_isin, "keyfigures"))
render_data_section("Key Figures", keyfigures_df)
