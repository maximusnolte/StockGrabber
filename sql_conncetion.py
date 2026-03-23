from datetime import datetime
from pathlib import Path
from shutil import copy2
from sqlalchemy import (
    create_engine,
    Column,
    String,
    Float,
    ForeignKey,
    DateTime,
    Table,
    inspect,
    insert,
    select,
    desc,
)
from sqlalchemy.orm import DeclarativeBase, relationship, Session
from sqlalchemy.exc import OperationalError

from grabber_utils import check_isin, calculate_isin_check_digit

engine = create_engine('sqlite:///stocks.db')
DB_PATH = Path(__file__).resolve().parent / 'stocks.db'


class Base(DeclarativeBase):
    pass


class Stock(Base):
    """Stammdaten einer Aktie"""
    __tablename__ = 'stocks'

    isin = Column(String, primary_key=True)
    company_name = Column(String)
    symbol = Column(String)
    sector = Column(String)
    industry = Column(String)
    last_updated = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Beziehungen zu anderen Tabellen
    keyfigures = relationship('KeyFigures', back_populates='stock', uselist=False, cascade='all, delete-orphan')
    analysis = relationship('Analysis', back_populates='stock', uselist=False, cascade='all, delete-orphan')


class KeyFigures(Base):
    """Kennzahlen einer Aktie"""
    __tablename__ = 'keyfigures'

    isin = Column(String, ForeignKey('stocks.isin'), primary_key=True)
    currency_sign = Column(String)
    dividend_yield = Column(Float)
    dividend_per_share = Column(Float)
    price_earnings_ratio = Column(Float)
    market_capitalisation = Column(Float)
    fifty_two_week_low = Column(Float)
    fifty_two_week_high = Column(Float)
    last_updated = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    stock = relationship('Stock', back_populates='keyfigures')


class Analysis(Base):
    """Analysten-Einschätzungen einer Aktie"""
    __tablename__ = 'analysis'

    isin = Column(String, ForeignKey('stocks.isin'), primary_key=True)
    average_price = Column(Float)
    currency = Column(String)
    potential = Column(Float)
    positive = Column(String)
    neutral = Column(String)
    negative = Column(String)
    last_updated = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    stock = relationship('Stock', back_populates='analysis')


# History wird als eigene Tabelle pro ISIN angelegt: history_<ISIN>
_HISTORY_TABLE_CACHE: dict[str, Table] = {}


def _validate_isin(isin: str) -> str:
    normalized = isin.strip().upper()
    if not check_isin(normalized):
        raise ValueError(f"Ungueltige ISIN: {isin}")
    return normalized


def _history_table_name(isin: str) -> str:
    return f"history_{_validate_isin(isin)}"


def _get_history_table(isin: str, bind=None) -> Table:
    table_name = _history_table_name(isin)
    cached = _HISTORY_TABLE_CACHE.get(table_name)
    if cached is not None:
        if bind is not None:
            cached.create(bind=bind, checkfirst=True)
        return cached

    table = Table(
        table_name,
        Base.metadata,
        Column('id', String, primary_key=True),
        Column('time_range', String, nullable=False),
        Column('date', DateTime, nullable=False),
        Column('y', Float, nullable=False),
        Column('last_updated', DateTime, default=datetime.utcnow, onupdate=datetime.utcnow),
        extend_existing=True,
    )
    table.create(bind=bind or engine, checkfirst=True)
    _HISTORY_TABLE_CACHE[table_name] = table
    return table


def _create_db_backup() -> Path:
    """Erstellt ein timestamped Backup der SQLite-DB."""
    if not DB_PATH.exists():
        return DB_PATH
    backup_path = DB_PATH.with_name(f"stocks_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    copy2(DB_PATH, backup_path)
    return backup_path


def _ensure_column_exists(table_name: str, column_name: str, column_sql_type: str) -> None:
    """Ergaenzt eine Spalte, falls sie in einer bestehenden SQLite-Tabelle fehlt."""
    inspector = inspect(engine)
    if not inspector.has_table(table_name):
        return

    existing_columns = {column['name'] for column in inspector.get_columns(table_name)}
    if column_name in existing_columns:
        return

    with engine.begin() as conn:
        conn.exec_driver_sql(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql_type}"
        )


def ensure_legacy_schema_compatibility() -> None:
    """Macht bestehende DB-Schemata kompatibel mit den aktuellen Modellen."""
    required_columns = {
        'stocks': {'last_updated': 'DATETIME'},
        'keyfigures': {'last_updated': 'DATETIME'},
        'analysis': {'last_updated': 'DATETIME'},
        'history': {'last_updated': 'DATETIME'},
    }
    for table_name, columns in required_columns.items():
        for column_name, column_sql_type in columns.items():
            _ensure_column_exists(table_name, column_name, column_sql_type)


def migrate_legacy_history_table(drop_legacy: bool = False) -> None:
    """Migriert Daten aus der alten Tabelle `history` in `history_<ISIN>` Tabellen."""
    inspector = inspect(engine)
    if not inspector.has_table('history'):
        print("Keine Legacy-Tabelle 'history' gefunden.")
        return

    legacy = Table('history', Base.metadata, autoload_with=engine)
    inserted = 0

    with engine.begin() as conn:
        for row in conn.execute(select(legacy)):
            row_map = row._mapping
            isin = _validate_isin(row_map['isin'])
            target = _get_history_table(isin, bind=conn)
            stmt = insert(target).prefix_with('OR IGNORE').values(
                id=row_map['id'],
                time_range=row_map['time_range'],
                date=row_map['date'],
                y=row_map['y'],
                last_updated=row_map.get('last_updated') or datetime.utcnow(),
            )
            result = conn.execute(stmt)
            inserted += int(result.rowcount or 0)

        if drop_legacy:
            legacy.drop(conn, checkfirst=True)

    print(f"Migration abgeschlossen. Neue Datensaetze: {inserted}")


def migrate_database(drop_legacy_history: bool = False) -> None:
    """Fuehrt die komplette, idempotente DB-Migration aus."""
    backup = _create_db_backup()
    print(f"DB-Backup erstellt: {backup.name}")
    Base.metadata.create_all(engine)
    ensure_legacy_schema_compatibility()
    migrate_legacy_history_table(drop_legacy=drop_legacy_history)


Base.metadata.create_all(engine)
ensure_legacy_schema_compatibility()


# ---------------------------------------------------------------------------
# Methoden zum schrittweisen Befüllen der Datenbank
# ---------------------------------------------------------------------------

def add_stock(isin: str) -> None:
    """Legt eine neue Aktie nur mit der ISIN an."""
    with Session(engine) as session:
        if session.get(Stock, isin):
            print(f"ISIN {isin} existiert bereits.")
            return
        session.add(Stock(isin=isin))
        session.commit()
        print(f"Aktie {isin} hinzugefügt.")


def update_stock_info(isin: str, company_name: str = None, symbol: str = None,
                      sector: str = None, industry: str = None) -> None:
    """Aktualisiert die Stammdaten einer Aktie (company_name, symbol, sector, industry)."""
    with Session(engine) as session:
        stock = session.get(Stock, isin)
        if not stock:
            print(f"ISIN {isin} nicht gefunden.")
            return
        if company_name is not None:
            stock.company_name = company_name
        if symbol is not None:
            stock.symbol = symbol
        if sector is not None:
            stock.sector = sector
        if industry is not None:
            stock.industry = industry
        session.commit()
        print(f"Stammdaten für {isin} aktualisiert.")


def add_keyfigures(isin: str, currency_sign: str = None, dividend_yield: float = None,
                   dividend_per_share: float = None, price_earnings_ratio: float = None,
                   market_capitalisation: float = None, fifty_two_week_low: float = None,
                   fifty_two_week_high: float = None) -> None:
    """Fügt Kennzahlen zu einer Aktie hinzu oder aktualisiert sie."""
    with Session(engine) as session:
        stock = session.get(Stock, isin)
        if not stock:
            print(f"ISIN {isin} nicht gefunden.")
            return
        if stock.keyfigures is None:
            stock.keyfigures = KeyFigures(isin=isin)
        kf = stock.keyfigures
        if currency_sign is not None:
            kf.currency_sign = currency_sign
        if dividend_yield is not None:
            kf.dividend_yield = dividend_yield
        if dividend_per_share is not None:
            kf.dividend_per_share = dividend_per_share
        if price_earnings_ratio is not None:
            kf.price_earnings_ratio = price_earnings_ratio
        if market_capitalisation is not None:
            kf.market_capitalisation = market_capitalisation
        if fifty_two_week_low is not None:
            kf.fifty_two_week_low = fifty_two_week_low
        if fifty_two_week_high is not None:
            kf.fifty_two_week_high = fifty_two_week_high
        session.commit()
        print(f"Kennzahlen für {isin} gespeichert.")


def add_analysis(isin: str, average_price: float = None, currency: str = None,
                 potential: float = None, positive: str = None,
                 neutral: str = None, negative: str = None) -> None:
    """Fügt Analysedaten zu einer Aktie hinzu oder aktualisiert sie."""
    with Session(engine) as session:
        stock = session.get(Stock, isin)
        if not stock:
            print(f"ISIN {isin} nicht gefunden.")
            return
        if stock.analysis is None:
            stock.analysis = Analysis(isin=isin)
        a = stock.analysis
        if average_price is not None:
            a.average_price = average_price
        if currency is not None:
            a.currency = currency
        if potential is not None:
            a.potential = potential
        if positive is not None:
            a.positive = positive
        if neutral is not None:
            a.neutral = neutral
        if negative is not None:
            a.negative = negative
        session.commit()
        print(f"Analysedaten für {isin} gespeichert.")


def add_history(isin: str, time_range: str, date: datetime, y: float) -> None:
    """Fügt einen einzelnen historischen Datenpunkt in die ISIN-spezifische History-Tabelle hinzu."""
    normalized_isin = _validate_isin(isin)
    with Session(engine) as session:
        stock = session.get(Stock, normalized_isin)
        if not stock:
            print(f"ISIN {normalized_isin} nicht gefunden.")
            return

        history_table = _get_history_table(normalized_isin)
        entry_id = f"{normalized_isin}_{time_range}_{date.strftime('%Y-%m-%d-%H%M%S')}"
        stmt = insert(history_table).prefix_with('OR IGNORE').values(
            id=entry_id,
            time_range=time_range,
            date=date,
            y=y,
            last_updated=datetime.utcnow(),
        )
        session.execute(stmt)
        session.commit()


def add_history_bulk(isin: str, time_range: str, data: list[tuple]) -> None:
    """Fügt viele historische Datenpunkte auf einmal in die ISIN-spezifische History-Tabelle ein.
    data = Liste von (date: datetime, y: float) Tupeln
    """
    normalized_isin = _validate_isin(isin)
    with Session(engine) as session:
        stock = session.get(Stock, normalized_isin)
        if not stock:
            print(f"ISIN {normalized_isin} nicht gefunden.")
            return

        history_table = _get_history_table(normalized_isin)
        now = datetime.utcnow()
        rows = []
        seen_ids = set()

        for date, y in data:
            entry_id = f"{normalized_isin}_{time_range}_{date.strftime('%Y-%m-%d-%H%M%S')}"
            if entry_id in seen_ids:
                continue
            seen_ids.add(entry_id)
            rows.append(
                {
                    'id': entry_id,
                    'time_range': time_range,
                    'date': date,
                    'y': y,
                    'last_updated': now,
                }
            )

        if rows:
            stmt = insert(history_table).prefix_with('OR IGNORE')
            session.execute(stmt, rows)
        session.commit()
        print(f"{len(rows)} Datenpunkte für {normalized_isin} ({time_range}) verarbeitet.")


def get_history(
    isin: str,
    time_range: str | None = None,
    limit: int | None = None,
    newest_first: bool = False,
) -> list[dict]:
    """Liest History-Daten aus der ISIN-spezifischen Tabelle.

    Returns:
        list[dict]: Eintraege mit Schluesseln id, time_range, date, y, last_updated.
    """
    normalized_isin = _validate_isin(isin)
    table_name = _history_table_name(normalized_isin)

    if not inspect(engine).has_table(table_name):
        return []

    history_table = _get_history_table(normalized_isin)
    order_clause = desc(history_table.c.date) if newest_first else history_table.c.date

    stmt = select(history_table).order_by(order_clause)
    if time_range:
        stmt = stmt.where(history_table.c.time_range == time_range)
    if limit is not None:
        stmt = stmt.limit(limit)

    with Session(engine) as session:
        rows = session.execute(stmt).all()

    return [dict(row._mapping) for row in rows]


_SUPPORTED_TABLES = ('stocks', 'keyfigures', 'analysis')


def get_last_updated(isin: str, table: str) -> datetime | None:
    """Gibt den last_updated-Zeitstempel einer ISIN in einer bestimmten Tabelle zurueck.

    Args:
        isin (str):  Gueltige ISIN.
        table (str): Tabellenname – einer von 'stocks', 'keyfigures', 'analysis'
                     oder 'history' fuer die ISIN-spezifische History-Tabelle.

    Returns:
        datetime | None: Zeitstempel des letzten Updates oder None, falls kein Eintrag.

    Raises:
        ValueError: Bei ungueltiger ISIN oder nicht unterstuetztem Tabellennamen.
    """
    normalized_isin = _validate_isin(isin)

    if table == 'history':
        table_name = _history_table_name(normalized_isin)
        if not inspect(engine).has_table(table_name):
            return None
        tbl = _get_history_table(normalized_isin)
        stmt = (
            select(tbl.c.last_updated)
            .where(tbl.c.last_updated.isnot(None))
            .order_by(desc(tbl.c.last_updated))
            .limit(1)
        )
    elif table in _SUPPORTED_TABLES:
        if not inspect(engine).has_table(table):
            return None
        tbl = Table(table, Base.metadata, autoload_with=engine, extend_existing=True)
        isin_col = tbl.c.get('isin')
        if isin_col is None:
            raise ValueError(f"Tabelle '{table}' hat keine isin-Spalte.")
        stmt = (
            select(tbl.c.last_updated)
            .where(isin_col == normalized_isin)
            .limit(1)
        )
    else:
        raise ValueError(
            f"Unbekannte Tabelle '{table}'. "
            f"Erlaubt: {list(_SUPPORTED_TABLES) + ['history']}"
        )

    with Session(engine) as session:
        result = session.execute(stmt).scalar_one_or_none()
    return result


def remove_stock(isin: str) -> None:
    """Löscht eine Aktie und alle zugehörigen Daten (inkl. ISIN-History-Tabelle)."""
    normalized_isin = _validate_isin(isin)
    with Session(engine) as session:
        stock = session.get(Stock, normalized_isin)
        if not stock:
            print(f"ISIN {normalized_isin} nicht gefunden.")
            return
        session.delete(stock)
        session.commit()

    history_table = _get_history_table(normalized_isin)
    history_table.drop(engine, checkfirst=True)
    _HISTORY_TABLE_CACHE.pop(history_table.name, None)
    print(f"Aktie {normalized_isin} und alle zugehörigen Daten gelöscht.")


if __name__ == '__main__':
    print('Starte DB-Migration...')
    migrate_database(drop_legacy_history=False)

    print('Starte kurzen Smoke-Test fuer History-Tabellen...')
    test_base = 'ZZ000000000'
    test_isin = f"{test_base}{calculate_isin_check_digit(test_base)}"

    created_for_test = False
    try:
        with Session(engine) as session:
            if not session.get(Stock, test_isin):
                session.add(Stock(isin=test_isin, company_name='SMOKE_TEST_STOCK'))
                session.commit()
                created_for_test = True

        add_history(test_isin, 'OneWeek', datetime.utcnow(), 123.45)
        rows = get_history(test_isin, time_range='OneWeek', limit=1, newest_first=True)
        print(f"Smoke-Test PASS: {len(rows)} Eintrag/Eitraege gefunden.")
    except OperationalError as error:
        print('Smoke-Test fehlgeschlagen.')
        print(f'Details: {error}')
    finally:
        if created_for_test:
            #remove_stock(test_isin)
            #print(f'Testdaten fuer {test_isin} wurden entfernt.')
            pass
