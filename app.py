# Generowanie pliku app.py (do uruchomienia w Streamlit / przesłania na GitHub)
# można usunąć znak '#' celem zbudowania pliku app.py
#%%writefile app.py

# ===============================================================================
# SEGMENT 1: IMPORTY I KONFIGURACJA APLIKACJI STREAMLIT
# Ładujemy wymagane biblioteki oraz ustawiamy tytuł, ikonę i szeroki układ strony.
# ================================================================================

import json
import os
import random
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(
    page_title="Przetargi publiczne na produkty",
    page_icon="🗺️",
    layout="wide",
)

# ======================================================================================================================================================
# SEGMENT 2: ŚCIEŻKI PLIKÓW, ADRESY URL I SŁOWNIKI MAPUJĄCE
# Definiujemy ścieżkę do pliku CSV utrzymywanego w repozytorium GitHub, adres GeoJSON województw, endpoint API BZP oraz słowniki tłumaczące CPV i TERYT.
# ======================================================================================================================================================

CSV_PATH = "bzp_products_delivery.csv"
GEOJSON_URL = "https://raw.githubusercontent.com/jusuff/PolandGeoJson/main/data/poland.voivodeships.json"
BZP_API_URL = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"

# Tłumaczenie pierwszych 2 cyfr kodu CPV na nazwy kategorii produktów

CPV_2DIGIT_LABELS = {
    "03": "Rolnictwo, leśnictwo i rybołówstwo",
    "09": "Produkty naftowe, paliwa, energia elektryczna",
    "14": "Produkty górnicze i podstawowe metale",
    "15": "Żywność, napoje i wyroby pokrewne",
    "18": "Odzież, obuwie i bagaż",
    "19": "Skóra, wyroby skórzane i tekstylia",
    "22": "Druki i materiały pokrewne",
    "24": "Produkty chemiczne",
    "30": "Maszyny biurowe i sprzęt komputerowy",
    "31": "Maszyny i urządzenia elektryczne",
    "32": "Sprzęt radiowy, telewizyjny i telekomunikacyjny",
    "33": "Wyroby medyczne, farmaceutyki i higiena",
    "34": "Środki transportu i wyroby pokrewne",
    "35": "Sprzęt obronny, policyjny i bezpieczeństwa",
    "37": "Sprzęt sportowy, gry, zabawki i instrumenty",
    "38": "Sprzęt laboratoryjny, optyczny i precyzyjny",
    "39": "Meble, wyposażenie i urządzenia domowe",
    "42": "Przemysłowe maszyny i urządzenia",
    "43": "Maszyny dla górnictwa, budownictwa i rolnictwa",
    "44": "Konstrukcje i materiały budowlane",
    "48": "Pakiety oprogramowania i systemy informatyczne",
}

# Mapowanie dwucyfrowego kodu TERYT na nazwę województwa

TERYT_2DIG_TO_NAME = {
    "02": "Dolnośląskie",
    "04": "Kujawsko-pomorskie",
    "06": "Lubelskie",
    "08": "Lubuskie",
    "10": "Łódzkie",
    "12": "Małopolskie",
    "14": "Mazowieckie",
    "16": "Opolskie",
    "18": "Podkarpackie",
    "20": "Podlaskie",
    "22": "Pomorskie",
    "24": "Śląskie",
    "26": "Świętokrzyskie",
    "28": "Warmińsko-mazurskie",
    "30": "Wielkopolskie",
    "32": "Zachodniopomorskie",
}

# Polskie nazwy dni tygodnia oraz funkcje rozpoznające weekendy i święta państwowe

PL_WEEKDAYS = {
    0: "Poniedziałek",
    1: "Wtorek",
    2: "Środa",
    3: "Czwartek",
    4: "Piątek",
    5: "Sobota",
    6: "Niedziela",
}


def _easter_sunday(year: int):
    """Wyznacza datę Wielkanocy dla zadanego roku (algorytm Anonymous Gregorian)."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime(year, month, day).date()


def classify_polish_day(d):
    """
    Zwraca krotkę: (nazwa_dnia_tygodnia, status_dnia, czy_weekend_lub_swieto).
    Uwzględnia soboty, niedziele oraz polskie święta ustawowo wolne od pracy.
    """
    if pd.isna(d):
        return ("Nieznany", "Nieznany", False)

    dt = d if not isinstance(d, pd.Timestamp) else d.date()
    weekday_name = PL_WEEKDAYS.get(dt.weekday(), "")
    is_weekend = dt.weekday() in (5, 6)

    fixed_holidays = {
        (1, 1): "Nowy Rok",
        (1, 6): "Święto Trzech Króli",
        (5, 1): "Święto Pracy",
        (5, 3): "Święto Narodowe Trzeciego Maja",
        (8, 15): "Wniebowzięcie NMP / Święto Wojska Polskiego",
        (11, 1): "Wszystkich Świętych",
        (11, 11): "Narodowe Święto Niepodległości",
        (12, 25): "Boże Narodzenie (pierwszy dzień)",
        (12, 26): "Boże Narodzenie (drugi dzień)",
    }

    easter = _easter_sunday(dt.year)
    movable_holidays = {
        easter: "Wielkanoc",
        easter + timedelta(days=1): "Poniedziałek Wielkanocny",
        easter + timedelta(days=60): "Boże Ciało",
    }

    holiday_name = fixed_holidays.get((dt.month, dt.day)) or movable_holidays.get(dt)

    if holiday_name and is_weekend:
        return (weekday_name, f"Święto ({holiday_name}) + Weekend", True)
    if holiday_name:
        return (weekday_name, f"Święto ({holiday_name})", True)
    if is_weekend:
        return (weekday_name, "Weekend", True)
    return (weekday_name, "Dzień roboczy", False)


# ==========================================================================================================================================================================================================================
# SEGMENT 3: FUNKCJE CZYSZCZĄCE I POBIERANIE NAJŚWIEŻSZYCH DANYCH Z API BZP
# Wyciągamy prefiksy CPV i kody TERYT, a także pobieramy z API BZP najświeższe ogłoszenia od bieżącego momentu wstecz, sortujemy malejąco po dacie publikacji i zwracamy do 500 najnowszych zamówień na produkty (Delivery).
# ==========================================================================================================================================================================================================================

def extract_cpv_prefix(val) -> str:
    """Wyciąga 2 pierwsze cyfry z kodu CPV; w razie braku zwraca 'Brak CPV' lub 'Inne'."""
    if pd.isna(val):
        return "Brak CPV"
    digits = "".join(ch for ch in str(val) if ch.isdigit())
    return digits[:2] if len(digits) >= 2 else "Inne"


def extract_teryt_2dig(val) -> str:
    """Normalizuje wartość województwa (np. 'PL14', '14', '14.0') do 2-cyfrowego kodu TERYT."""
    if pd.isna(val):
        return ""
    s = str(val).strip()
    if "." in s and s.replace(".", "", 1).isdigit():
        s = s.split(".")[0]
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) >= 2:
        return digits[:2].zfill(2)
    if len(digits) == 1:
        return digits.zfill(2)
    return ""


def _live_get_batch(session: requests.Session, params: dict) -> list[dict]:
    """Wykonuje zapytanie GET do API BZP z odstępem między próbami oraz obsługą 429/5xx."""
    headers = {"User-Agent": "Streamlit-BZP-App/1.0", "Accept": "application/json"}
    for attempt in range(1, 6):
        time.sleep(0.5 + random.uniform(0.05, 0.2))
        try:
            resp = session.get(BZP_API_URL, params=params, headers=headers, timeout=30)
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, list):
                    return payload
                if isinstance(payload, dict):
                    for key in ("items", "results", "data", "notices"):
                        if isinstance(payload.get(key), list):
                            return payload[key]
                return []
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait = int(retry_after) + 1 if (retry_after and retry_after.isdigit()) else min(45, 2**attempt)
                time.sleep(wait)
            elif resp.status_code >= 500:
                time.sleep(min(30, 2**attempt))
            else:
                return []
        except requests.RequestException:
            time.sleep(min(30, 2**attempt))
    return []


@st.cache_data(ttl=600, show_spinner="Pobieranie najświeższych 500 zamówień z API e-Zamówień...")
def fetch_live_500_delivery(refresh_nonce: int = 0) -> pd.DataFrame:
    """
    Pobiera na żywo najświeższe ogłoszenia z API BZP (idąc wstecz od aktualnego czasu UTC),
    filtruje wyłącznie zamówienia na produkty (Delivery), sortuje malejąco po publicationDate
    i zwraca maksymalnie 500 najbardziej aktualnych rekordów.
    """
    _ = refresh_nonce
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    collected_delivery: list[dict] = []
    seen_ids: set[str] = set()

    # Sprawdzamy najpierw ostatnie 3 dni, a jeśli dostaw jest mniej niż 500, cofamy się dalej (do 21 dni)

    windows = [
        (now_utc - timedelta(days=3), now_utc),
        (now_utc - timedelta(days=7), now_utc - timedelta(days=3, seconds=1)),
        (now_utc - timedelta(days=14), now_utc - timedelta(days=7, seconds=1)),
        (now_utc - timedelta(days=21), now_utc - timedelta(days=14, seconds=1)),
    ]

    with requests.Session() as session:
        for win_from, win_to in windows:
            if len(collected_delivery) >= 500:
                break

            search_after = None
            while True:
                params = {
                    "NoticeType": "ContractNotice",
                    "PublicationDateFrom": win_from.strftime("%Y-%m-%dT%H:%M:%S"),
                    "PublicationDateTo": win_to.strftime("%Y-%m-%dT%H:%M:%S"),
                    "PageSize": 500,
                }
                if search_after:
                    params["SearchAfter"] = search_after

                batch = _live_get_batch(session, params)
                if not batch:
                    break

                for row in batch:
                    rid = str(row.get("objectId") or row.get("bzpNumber") or "")
                    if rid and rid in seen_ids:
                        continue
                    if rid:
                        seen_ids.add(rid)

                    if str(row.get("orderType", "")).strip() == "Delivery":
                        collected_delivery.append(row)

                if len(batch) < 500:
                    break

                last_id = batch[-1].get("objectId")
                if not last_id or last_id == search_after:
                    break
                search_after = last_id

    if not collected_delivery:
        return pd.DataFrame()

    df_deliv = pd.DataFrame(collected_delivery)

    # Sortujemy malejąco po dacie publikacji, aby otrzymywać najświeższe zamówienia

    if "publicationDate" in df_deliv.columns:
        parsed_pub = pd.to_datetime(df_deliv["publicationDate"], errors="coerce", utc=True)
        df_deliv = (
            df_deliv.assign(_pub_sort=parsed_pub)
            .sort_values("_pub_sort", ascending=False, na_position="last")
            .drop(columns=["_pub_sort"])
        )

    return df_deliv.head(500).reset_index(drop=True)


# ========================================================================================================================================
# SEGMENT 4: PRZYGOTOWANIE TABELI I RYSOWANIE MAPY HOT-SPOTÓW
# Standaryzujemy daty, kategorie CPV, miasta i kody TERYT, ładujemy GeoJSON województw i rysujemy mapę bez zewnętrznych kafelków mapowych.
# ========================================================================================================================================

def prepare_df(data: pd.DataFrame) -> pd.DataFrame:
    """Filtruje dostawy (Delivery) oraz przygotowuje kolumny daty, CPV, miasta i województwa."""
    if data.empty:
        return data
    d = data.copy()
    if "orderType" in d.columns:
        d = d[d["orderType"].astype(str).str.strip() == "Delivery"].copy()

    # Parsowanie daty publikacji do obiektu datetime.date w strefie Europe/Warsaw

    if "publicationDate" in d.columns:
        dt_series = pd.to_datetime(d["publicationDate"], errors="coerce", utc=True)
        d["pub_date"] = dt_series.dt.tz_convert("Europe/Warsaw").dt.date
    else:
        d["pub_date"] = pd.NaT

    d["cpv_2digit"] = d["cpvCode"].apply(extract_cpv_prefix) if "cpvCode" in d.columns else "Brak CPV"
    d["product_category"] = d["cpv_2digit"].apply(lambda c: CPV_2DIGIT_LABELS.get(c, f"CPV {c}"))

    d["city_clean"] = (
        d["organizationCity"]
        .fillna("Nieznane")
        .astype(str)
        .str.strip()
        .str.replace(r"^(m\.|m\.st\.|gm\.)\s*", "", regex=True)
        .str.title()
        if "organizationCity" in d.columns
        else "Nieznane"
    )

    d["teryt_2dig"] = d["organizationProvince"].apply(extract_teryt_2dig) if "organizationProvince" in d.columns else ""
    d["wojewodztwo"] = d["teryt_2dig"].map(TERYT_2DIG_TO_NAME).fillna("Nieokreślone")
    return d.reset_index(drop=True)


@st.cache_data(ttl=1800, show_spinner="Ładowanie granic województw (poland.voivodeships.json)...")
def load_voiv_geojson() -> dict:
    """Pobiera GeoJSON województw i ujednolica kod 'terc' do postaci 2-cyfrowej ('terc_2dig')."""
    req = urllib.request.Request(GEOJSON_URL, headers={"User-Agent": "Streamlit-BZP-App/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        geojson_data = json.loads(resp.read().decode("utf-8"))
    for feat in geojson_data.get("features", []):
        props = feat.setdefault("properties", {})
        raw_terc = str(props.get("terc", "")).strip()
        digits = "".join(ch for ch in raw_terc if ch.isdigit())
        props["terc_2dig"] = digits[:2].zfill(2) if digits else raw_terc
        if not props.get("name"):
            props["name"] = TERYT_2DIG_TO_NAME.get(props["terc_2dig"], props["terc_2dig"])
    return geojson_data


def feature_centroid(geometry: dict) -> tuple[float, float]:
    """Wyznacza przybliżony środek ciężkości (lon, lat) z geometrii poligonu/multipoligonu."""
    coords: list[tuple[float, float]] = []

    def collect_pts(obj):
        if isinstance(obj, (list, tuple)):
            if len(obj) >= 2 and all(isinstance(x, (int, float)) for x in obj[:2]):
                coords.append((float(obj[0]), float(obj[1])))
            else:
                for item in obj:
                    collect_pts(item)

    collect_pts(geometry.get("coordinates", []))
    if not coords:
        return np.nan, np.nan
    return float(np.mean([p[0] for p in coords])), float(np.mean([p[1] for p in coords]))


def render_hotspot_map_matplotlib(voiv_geojson: dict, counts_by_teryt: dict[str, int], title_suffix: str):
    """Rysuje mapę województw i ognisk (hot-spotów) na podstawie poland.voivodeships.json."""
    hotspot_rows = []
    for feat in voiv_geojson.get("features", []):
        props = feat.get("properties", {})
        t_code = str(props.get("terc_2dig", "")).strip().zfill(2)
        w_name = props.get("name", TERYT_2DIG_TO_NAME.get(t_code, t_code))
        lon_c, lat_c = feature_centroid(feat.get("geometry", {}))
        if not np.isnan(lat_c) and not np.isnan(lon_c):
            hotspot_rows.append(
                {
                    "teryt_2dig": t_code,
                    "wojewodztwo": w_name,
                    "lat": lat_c,
                    "lon": lon_c,
                    "liczba_przetargow": int(counts_by_teryt.get(t_code, 0)),
                }
            )
    df_hot = pd.DataFrame(hotspot_rows)

    vals = df_hot["liczba_przetargow"].tolist() if not df_hot.empty else [0]
    vmin, vmax = min(vals), max(vals)
    if vmin == vmax:
        vmax = vmin + 1

    cmap = plt.cm.YlOrRd
    norm = plt.Normalize(vmin=vmin, vmax=vmax)

    fig, ax = plt.subplots(figsize=(8.5, 8.5))
    patches = []
    patch_colors = []

    def add_poly(coords_list, fill_color):
        if not coords_list:
            return
        outer = coords_list[0]
        if len(outer) >= 3:
            xy = np.array([(pt[0], pt[1]) for pt in outer if len(pt) >= 2], dtype=float)
            if len(xy) >= 3:
                patches.append(Polygon(xy, closed=True))
                patch_colors.append(fill_color)

    for feat in voiv_geojson.get("features", []):
        props = feat.get("properties", {})
        t_code = str(props.get("terc_2dig", "")).strip().zfill(2)
        cnt = int(counts_by_teryt.get(t_code, 0))
        color = cmap(norm(cnt))
        geom = feat.get("geometry", {})
        if geom.get("type") == "Polygon":
            add_poly(geom.get("coordinates", []), color)
        elif geom.get("type") == "MultiPolygon":
            for poly in geom.get("coordinates", []):
                add_poly(poly, color)

    ax.add_collection(
        PatchCollection(patches, facecolor=patch_colors, edgecolor="#333333", linewidth=0.9, alpha=0.88)
    )

    if not df_hot.empty:
        max_cnt = max(int(df_hot["liczba_przetargow"].max()), 1)
        sizes = (df_hot["liczba_przetargow"] / max_cnt) * 650 + 80
        ax.scatter(
            df_hot["lon"],
            df_hot["lat"],
            s=sizes,
            c=df_hot["liczba_przetargow"],
            cmap="hot",
            edgecolors="#111111",
            linewidths=1.1,
            alpha=0.85,
            zorder=4,
        )
        for _, r in df_hot.iterrows():
            ax.text(
                r["lon"],
                r["lat"],
                f"{r['wojewodztwo'][:6]}.\n({int(r['liczba_przetargow'])})",
                fontsize=7.2,
                ha="center",
                va="center",
                color="#111111",
                fontweight="bold",
                zorder=5,
                bbox=dict(boxstyle="round,pad=0.14", facecolor="white", alpha=0.72, edgecolor="none"),
            )

    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    sm.set_array([])
    cbar = fig.colorbar(sm, ax=ax, fraction=0.036, pad=0.02)
    cbar.set_label("Liczba przetargów", fontsize=9.5)

    ax.set_xlim(13.8, 24.5)
    ax.set_ylim(48.9, 55.1)
    ax.set_aspect(1.35)
    ax.set_title(f"Mapa hot-spotów Polski ({title_suffix})", fontsize=11, pad=10)
    ax.set_xlabel("Długość geograficzna (°E)")
    ax.set_ylabel("Szerokość geograficzna (°N)")
    ax.grid(True, linestyle="--", alpha=0.35)
    plt.tight_layout()
    return fig


# ============================================================================================================================================
# SEGMENT 5: PRZEŁĄCZNIK ŹRÓDŁA DANYCH (CSV Z REPOZYTORIUM / ŻYWE API 500) ORAZ FILTRY
# Zapewniamy widoczny przełącznik segmentowy między wczytaniem pliku CSV z repozytorium a podłączeniem na żywo do API (ostatnie 500 zamówień).
# ============================================================================================================================================

if "api_refresh_nonce" not in st.session_state:
    st.session_state["api_refresh_nonce"] = 0

if "prev_source_choice" not in st.session_state:
    st.session_state["prev_source_choice"] = "Plik CSV"

st.sidebar.header("1. Źródło danych")

source_options = ["Plik CSV", "Żywe API (500)"]
if hasattr(st.sidebar, "segmented_control"):
    selected_source = st.sidebar.segmented_control(
        "Tryb źródła danych:",
        options=source_options,
        default=st.session_state["prev_source_choice"],
        width="stretch",
    )
    if not selected_source:
        selected_source = st.session_state["prev_source_choice"]
else:
    selected_source = st.sidebar.radio(
        "Tryb źródła danych:",
        options=source_options,
        index=0 if st.session_state["prev_source_choice"] == "Plik CSV" else 1,
    )

st.session_state["prev_source_choice"] = selected_source

if selected_source == "Żywe API (500)":
    if st.sidebar.button("Pobierz świeże 500 z API", width="stretch"):
        st.session_state["api_refresh_nonce"] += 1
        st.cache_data.clear()
        st.rerun()

    raw_df = fetch_live_500_delivery(refresh_nonce=st.session_state["api_refresh_nonce"])
    source_label = "Żywe API BZP (ostatnie 500 zamówień, filtr: Delivery)"
else:
    if os.path.exists(CSV_PATH):
        raw_df = pd.read_csv(CSV_PATH)
        source_label = f"Plik CSV z repozytorium ({CSV_PATH})"
    else:
        raw_df = pd.DataFrame()
        source_label = f"Brak pliku {CSV_PATH} w repozytorium"

df_all = prepare_df(raw_df)

if df_all.empty:
    st.warning("Brak danych o przetargach typu Dostawy dla wybranego źródła.")
    st.stop()

# Filtrowanie według dat publikacji przetargów

st.sidebar.header("2. Wybór daty / okresu")
valid_dates = sorted(df_all["pub_date"].dropna().unique())

if valid_dates:
    min_d, max_d = valid_dates[0], valid_dates[-1]
    date_mode = st.sidebar.radio(
        "Tryb filtrowania daty:",
        options=["Konkretny dzień", "Zakres dat (od – do)", "Cały dostępny okres"],
        index=1,
    )

    # Filtr na jeden wybrany dzień

    if date_mode == "Konkretny dzień":
        selected_day = st.sidebar.date_input(
            "Wybierz dzień publikacji:",
            value=max_d,
            min_value=min_d,
            max_value=max_d,
        )
        df_filtered = df_all[df_all["pub_date"] == selected_day].copy()
        period_label = f"dzień: {selected_day}"

    # Filtr okresowy

    elif date_mode == "Zakres dat (od – do)":
        default_start = max(min_d, max_d - timedelta(days=6))
        picked = st.sidebar.date_input(
            "Wybierz zakres dat:",
            value=(default_start, max_d),
            min_value=min_d,
            max_value=max_d,
        )

        if isinstance(picked, (list, tuple)):
            if len(picked) == 2:
                d_from, d_to = picked[0], picked[1]
            elif len(picked) == 1:
                d_from = d_to = picked[0]
                st.sidebar.caption("Wybierz drugą datę, aby zawęzić koniec zakresu.")
            else:
                d_from, d_to = min_d, max_d
        else:
            d_from = d_to = picked

        if d_from > d_to:
            d_from, d_to = d_to, d_from

        df_filtered = df_all[(df_all["pub_date"] >= d_from) & (df_all["pub_date"] <= d_to)].copy()
        period_label = f"okres: {d_from} – {d_to}"
    else:
        df_filtered = df_all.copy()
        period_label = f"cały zbiór: {min_d} – {max_d}"
else:
    df_filtered = df_all.copy()
    period_label = "brak daty publikacji"

# Filtry kategorii CPV

categories_available = ["Wszystkie"] + sorted(df_filtered["product_category"].dropna().unique().tolist())
selected_cat = st.sidebar.selectbox("Kategoria produktu (CPV):", categories_available)
if selected_cat != "Wszystkie":
    df_filtered = df_filtered[df_filtered["product_category"] == selected_cat].copy()

# Guzik Konsola Administratora

ADMIN_CONSOLE_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

st.sidebar.markdown("---")
st.sidebar.markdown(
    f"""
    <div style="margin-top: 8px; margin-bottom: 12px;">
        <a href="{ADMIN_CONSOLE_URL}" target="_blank" rel="noopener noreferrer"
           style="
               display: block;
               width: 100%;
               text-align: center;
               padding: 0.5rem 0.9rem;
               background-color: #262730;
               color: #ffffff;
               text-decoration: none;
               border-radius: 0.5rem;
               border: 1px solid rgba(250, 250, 250, 0.25);
               font-weight: 500;
               font-size: 0.9rem;
               box-sizing: border-box;
           ">
            Konsola Administratora
        </a>
    </div>
    """,
    unsafe_allow_html=True,
)


# =======================================================================================================
# SEGMENT 6: METRYKI, WYKRESY (DYNAMIKA Z DNIAMI TYGODNIA, TOP 10 PRODUKTÓW, TOP 10 MIAST),
# MAPA HOT-SPOTÓW, PODGLĄD TABELI
# =======================================================================================================

st.title("Przetargi publiczne na produkty (e-Zamówienia / BZP)")
st.caption(f"Źródło: **{source_label}** | Filtr: **{period_label}** | Kategoria: **{selected_cat}**")

c1, c2, c3 = st.columns(3)
c1.metric("Liczba przetargów", len(df_filtered))
c2.metric("Unikalne miasta zamawiających", df_filtered["city_clean"].nunique() if not df_filtered.empty else 0)
c3.metric("Kategorie produktów (CPV)", df_filtered["cpv_2digit"].nunique() if not df_filtered.empty else 0)

if df_filtered.empty:
    st.info("Dla wybranej daty lub kategorii nie ma ogłoszeń. Wybierz inny dzień lub szerszy zakres.")
    st.stop()

count_col = "objectId" if "objectId" in df_filtered.columns else "city_clean"
total_n = max(len(df_filtered), 1)

st.subheader("Dynamika liczby przetargów w czasie")
daily_counts = (
    df_filtered.dropna(subset=["pub_date"])
    .groupby("pub_date", as_index=False)
    .agg(liczba_przetargow=(count_col, "count"))
    .sort_values("pub_date")
)
if not daily_counts.empty:
    day_info = daily_counts["pub_date"].apply(classify_polish_day)
    daily_counts["dzien_tygodnia"] = [x[0] for x in day_info]
    daily_counts["typ_dnia"] = [x[1] for x in day_info]
    daily_counts["czy_weekend_swieto"] = [x[2] for x in day_info]

    marker_colors = [
        "#E53935" if is_special else "#1F77B4"
        for is_special in daily_counts["czy_weekend_swieto"]
    ]

    fig_trend = go.Figure()

    fig_trend.add_trace(
        go.Scatter(
            x=daily_counts["pub_date"],
            y=daily_counts["liczba_przetargow"],
            mode="lines",
            line=dict(color="#90CAF9", width=2),
            name="Trend dzienny",
            hoverinfo="skip",
        )
    )

    fig_trend.add_trace(
        go.Scatter(
            x=daily_counts["pub_date"],
            y=daily_counts["liczba_przetargow"],
            mode="markers+text",
            text=daily_counts["dzien_tygodnia"].str[:3],
            textposition="top center",
            marker=dict(
                size=11,
                color=marker_colors,
                line=dict(width=1.5, color="#111111"),
            ),
            customdata=daily_counts[["dzien_tygodnia", "typ_dnia", "liczba_przetargow"]].values,
            hovertemplate=(
                "<b>Data: %{x}</b> (%{customdata[0]})<br>"
                "Status dnia: <b>%{customdata[1]}</b><br>"
                "Liczba przetargów: <b>%{customdata[2]}</b><extra></extra>"
            ),
            name="Dni (czerwony = weekend / święto)",
        )
    )

    fig_trend.update_layout(
        title=f"Liczba ogłoszeń na produkty w ujęciu dziennym ({period_label}) — czerwony: weekend lub święto",
        xaxis_title="Data publikacji",
        yaxis_title="Liczba przetargów",
        height=430,
        margin=dict(l=20, r=20, t=55, b=40),
    )
    st.plotly_chart(fig_trend, width="stretch")

col_left, col_right = st.columns(2)

with col_left:
    top10_prod = (
        df_filtered[df_filtered["cpv_2digit"] != "Brak CPV"]
        .groupby(["cpv_2digit", "product_category"], as_index=False)
        .agg(liczba_przetargow=(count_col, "count"))
        .sort_values("liczba_przetargow", ascending=False)
        .head(10)
    )
    top10_prod["udzial_proc"] = (top10_prod["liczba_przetargow"] / total_n * 100).round(2)

    fig_p = px.bar(
        top10_prod.sort_values("liczba_przetargow", ascending=True),
        x="liczba_przetargow",
        y="product_category",
        orientation="h",
        text="liczba_przetargow",
        hover_data=["cpv_2digit", "udzial_proc"],
        title="TOP 10 kategorii produktów (CPV)",
        labels={"liczba_przetargow": "Liczba przetargów", "product_category": "Kategoria"},
    )
    fig_p.update_traces(textposition="outside")
    st.plotly_chart(fig_p, width="stretch")

with col_right:
    top10_cities = (
        df_filtered[df_filtered["city_clean"] != "Nieznane"]
        .groupby("city_clean", as_index=False)
        .agg(
            liczba_przetargow=(count_col, "count"),
            kategorie=("product_category", "nunique"),
        )
        .sort_values("liczba_przetargow", ascending=False)
        .head(10)
    )
    top10_cities["udzial_proc"] = (top10_cities["liczba_przetargow"] / total_n * 100).round(2)

    fig_c = px.bar(
        top10_cities.sort_values("liczba_przetargow", ascending=True),
        x="liczba_przetargow",
        y="city_clean",
        orientation="h",
        text="liczba_przetargow",
        hover_data=["kategorie", "udzial_proc"],
        title="TOP 10 miast składających przetargi",
        labels={"liczba_przetargow": "Liczba przetargów", "city_clean": "Miasto"},
    )
    fig_c.update_traces(textposition="outside")
    st.plotly_chart(fig_c, width="stretch")

st.subheader("Mapa hot-spotów przetargowych według województw")
voiv_geojson = load_voiv_geojson()
woj_counts = (
    df_filtered[df_filtered["teryt_2dig"] != ""]
    .groupby("teryt_2dig", as_index=False)
    .agg(liczba_przetargow=(count_col, "count"))
)
counts_map = dict(zip(woj_counts["teryt_2dig"], woj_counts["liczba_przetargow"]))
fig_map = render_hotspot_map_matplotlib(voiv_geojson, counts_map, period_label)
st.pyplot(fig_map, width="stretch")

def build_ezamowienia_url(row: pd.Series) -> str:
    """Buduje adres URL do ogłoszenia w serwisie e-Zamówienia na podstawie objectId lub bzpNumber."""
    obj_id = str(row.get("objectId") or "").strip()
    bzp_num = str(row.get("bzpNumber") or "").strip()

    if obj_id and obj_id.lower() not in ("nan", "none"):
        return f"https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/{obj_id}"
    if bzp_num and bzp_num.lower() not in ("nan", "none"):
        return f"https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/{bzp_num}"
    return "https://ezamowienia.gov.pl/mo-client-board/bzp/list"


with st.expander("Podgląd przefiltrowanych ogłoszeń"):
    df_table = df_filtered.copy()
    df_table["link_ezamowienia"] = df_table.apply(build_ezamowienia_url, axis=1)

    preview_cols = [
        c
        for c in [
            "pub_date",
            "bzpNumber",
            "product_category",
            "cpvCode",
            "organizationName",
            "organizationNationalId",
            "city_clean",
            "wojewodztwo",
            "orderObject",
            "link_ezamowienia",
        ]
        if c in df_table.columns
    ]

    column_cfg = {
        "pub_date": st.column_config.DateColumn(
            label="Data publikacji",
            format="YYYY-MM-DD",
        ),
        "bzpNumber": st.column_config.TextColumn(
            label="Numer BZP",
        ),
        "product_category": st.column_config.TextColumn(
            label="Kategoria produktu",
        ),
        "cpvCode": st.column_config.TextColumn(
            label="Kod CPV",
        ),
        "organizationName": st.column_config.TextColumn(
            label="Zamawiający",
        ),
        "organizationNationalId": st.column_config.TextColumn(
            label="NIP",
        ),
        "city_clean": st.column_config.TextColumn(
            label="Miasto",
        ),
        "wojewodztwo": st.column_config.TextColumn(
            label="Województwo",
        ),
        "orderObject": st.column_config.TextColumn(
            label="Przedmiot zamówienia",
        ),
        "link_ezamowienia": st.column_config.LinkColumn(
            label="Link do ogłoszenia",
            display_text="Otwórz w e-Zamówieniach ↗",
        ),
    }

    st.dataframe(
        df_table[preview_cols].head(200),
        column_config=column_cfg,
        hide_index=True,
        width="stretch",
    )