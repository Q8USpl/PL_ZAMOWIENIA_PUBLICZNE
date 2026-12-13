# Generowanie pliku app.py (do uruchomienia w Streamlit / przesłania na GitHub)
# można wyłączyć celem zrobienia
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
import requests
import streamlit as st

st.set_page_config(
    page_title="Przetargi publiczne na produkty",
    page_icon="🗺️",
    layout="wide",
)

# =================================================================================================================================================================
# SEGMENT 2: ŚCIEŻKI PLIKÓW, ADRESY URL, DANE SZTYWNE I SŁOWNIKI MAPUJĄCE
# Definiujemy nazwy plików lokalnych (.parquet / .csv), źródło GeoJSON województw,
# endpoint API BZP, awaryjne dane sztywne oraz słowniki CPV i TERYT.
# =================================================================================================================================================================

PARQUET_PATH = "bzp_products_delivery.parquet"
CSV_PATH = "bzp_products_delivery.csv"
GEOJSON_URL = "https://raw.githubusercontent.com/jusuff/PolandGeoJson/main/data/poland.voivodeships.json"
BZP_API_URL = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"

# Sztywny zestaw zapasowy (gdy brak plików CSV/Parquet i brak odpowiedzi z API)
STATIC_FALLBACK_RECORDS = [
    {
        "objectId": "static-001",
        "bzpNumber": "2026/BZP 00000001/01",
        "publicationDate": "2026-12-01T10:00:00Z",
        "orderType": "Delivery",
        "orderObject": "Dostawa zestawów komputerowych i monitorów biurowych",
        "cpvCode": "30200000-1",
        "organizationName": "Urząd Miasta Stołecznego Warszawy",
        "organizationCity": "Warszawa",
        "organizationProvince": "PL14",
    },
    {
        "objectId": "static-002",
        "bzpNumber": "2026/BZP 00000002/01",
        "publicationDate": "2026-12-02T11:30:00Z",
        "orderType": "Delivery",
        "orderObject": "Dostawa wyrobów medycznych i środków dezynfekcyjnych",
        "cpvCode": "33100000-1",
        "organizationName": "Szpital Uniwersytecki w Krakowie",
        "organizationCity": "Kraków",
        "organizationProvince": "PL12",
    },
    {
        "objectId": "static-003",
        "bzpNumber": "2026/BZP 00000003/01",
        "publicationDate": "2026-12-03T09:15:00Z",
        "orderType": "Delivery",
        "orderObject": "Dostawa oleju napędowego i etyliny dla taboru",
        "cpvCode": "09134100-8",
        "organizationName": "Zarząd Transportu Miejskiego w Gdańsku",
        "organizationCity": "Gdańsk",
        "organizationProvince": "PL22",
    },
    {
        "objectId": "static-004",
        "bzpNumber": "2026/BZP 00000004/01",
        "publicationDate": "2026-12-04T14:00:00Z",
        "orderType": "Delivery",
        "orderObject": "Dostawa mebli biurowych i szaf aktowych",
        "cpvCode": "39130000-2",
        "organizationName": "Urząd Marszałkowski Województwa Dolnośląskiego",
        "organizationCity": "Wrocław",
        "organizationProvince": "PL02",
    },
    {
        "objectId": "static-005",
        "bzpNumber": "2026/BZP 00000005/01",
        "publicationDate": "2026-12-05T08:45:00Z",
        "orderType": "Delivery",
        "orderObject": "Dostawa artykułów spożywczych do placówek oświatowych",
        "cpvCode": "15800000-6",
        "organizationName": "Miasto Poznań",
        "organizationCity": "Poznań",
        "organizationProvince": "PL30",
    },
]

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


# ================================================================================================================================================
# SEGMENT 3: FUNKCJE CZYSZCZĄCE, ZAPIS PLIKÓW I POBIERANIE Z API BZP
# Wyciągamy prefiksy CPV i kody TERYT, zapisujemy/odświeżamy pliki CSV oraz
# Parquet, wczytujemy dane sztywne oraz pobieramy do 500 zamówień z API BZP.
# ================================================================================================================================================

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


def save_csv_and_parquet(df_to_save: pd.DataFrame) -> None:
    """Zapisuje lub nadpisuje lokalne pliki Parquet oraz CSV."""
    if df_to_save is None or df_to_save.empty:
        return
    df_to_save.to_parquet(PARQUET_PATH, index=False)
    df_to_save.to_csv(CSV_PATH, index=False, encoding="utf-8-sig")


def load_static_dataset() -> tuple[pd.DataFrame, str]:
    """Wczytuje sztywny zbiór z Parquet/CSV lub awaryjnej listy rekordów."""
    if os.path.exists(PARQUET_PATH):
        return pd.read_parquet(PARQUET_PATH), f"Dane sztywne (plik: {PARQUET_PATH})"
    if os.path.exists(CSV_PATH):
        return pd.read_csv(CSV_PATH), f"Dane sztywne (plik: {CSV_PATH})"
    return pd.DataFrame(STATIC_FALLBACK_RECORDS), "Dane sztywne (wbudowany zestaw startowy)"


def _live_get_batch(session: requests.Session, params: dict) -> list[dict]:
    """Wykonuje zapytanie GET do API BZP z odstępem między próbami oraz obsługą 429/5xx."""
    headers = {"User-Agent": "Streamlit-BZP-App/1.0", "Accept": "application/json"}
    for attempt in range(1, 6):
        time.sleep(0.75 + random.uniform(0.05, 0.25))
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


@st.cache_data(ttl=1800, show_spinner="Pobieranie z API e-Zamówień (ostatnie 500 zamówień)...")
def fetch_live_500_delivery(refresh_nonce: int = 0) -> pd.DataFrame:
    """Pobiera z API BZP partię do 500 najnowszych ogłoszeń i filtruje produkty (Delivery)."""
    _ = refresh_nonce  # wymusza nowe pobranie przy zmianie licznika w session_state
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    start_dt = now_utc - timedelta(days=14)

    params = {
        "NoticeType": "ContractNotice",
        "PublicationDateFrom": start_dt.strftime("%Y-%m-%dT00:00:00"),
        "PublicationDateTo": now_utc.strftime("%Y-%m-%dT23:59:59"),
        "PageSize": 500,
    }

    with requests.Session() as session:
        batch = _live_get_batch(session, params)

    df_live = pd.DataFrame(batch)
    if df_live.empty or "orderType" not in df_live.columns:
        return pd.DataFrame()

    df_deliv = df_live[df_live["orderType"].astype(str).str.strip() == "Delivery"].copy()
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


# ===================================================================================================================================================================================================================
# SEGMENT 5: WCZYTYWANIE DANYCH SZTYWNYCH / POBIERANIE Z API (500) ORAZ FILTRY
# Zapewniamy osobne przełączanie między wczytywaniem danych sztywnych
# (pliki CSV/Parquet lub zestaw awaryjny) a żywym pobieraniem z API (ostatnie
# 500 zamówień), a także zapis/odświeżanie plików CSV i Parquet oraz filtry.
# ===================================================================================================================================================================================================================

if "data_mode" not in st.session_state:
    st.session_state["data_mode"] = "static"  # "static" albo "api_500"

if "api_refresh_nonce" not in st.session_state:
    st.session_state["api_refresh_nonce"] = 0

st.sidebar.header("1. Źródło danych")

col_s1, col_s2 = st.sidebar.columns(2)
with col_s1:
    if st.button("Dane sztywne", width="stretch"):
        st.session_state["data_mode"] = "static"
        st.rerun()

with col_s2:
    if st.button("API (500)", width="stretch"):
        st.session_state["data_mode"] = "api_500"
        st.session_state["api_refresh_nonce"] += 1
        st.rerun()

if st.session_state["data_mode"] == "api_500":
    raw_df = fetch_live_500_delivery(refresh_nonce=st.session_state["api_refresh_nonce"])
    if raw_df.empty:
        st.sidebar.warning("API nie zwróciło zamówień Delivery — wczytano dane sztywne.")
        raw_df, source_label = load_static_dataset()
    else:
        source_label = "Żywe API BZP (ostatnie 500 zamówień, filtr: Delivery)"
else:
    raw_df, source_label = load_static_dataset()

# Przycisk zapisu / aktualizacji plików CSV oraz Parquet
if raw_df is not None and not raw_df.empty:
    if st.sidebar.button("Zapisz / odśwież CSV i Parquet", width="stretch"):
        save_csv_and_parquet(raw_df)
        st.sidebar.success("Zapisano bzp_products_delivery.csv oraz bzp_products_delivery.parquet.")

df_all = prepare_df(raw_df)

if df_all.empty:
    st.warning("Brak danych o przetargach typu Dostawy. Spróbuj przełączyć źródło danych.")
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
# SEGMENT 6: METRYKI, WYKRESY (DYNAMIKA, TOP 10 PRODUKTÓW, TOP 10 MIAST), MAPA HOT-SPOTÓW, PODGLĄD TABELI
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
    fig_trend = px.line(
        daily_counts,
        x="pub_date",
        y="liczba_przetargow",
        markers=True,
        title=f"Liczba ogłoszeń na produkty w ujęciu dziennym ({period_label})",
        labels={"pub_date": "Data publikacji", "liczba_przetargow": "Liczba przetargów"},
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

st.subheader("Mapa hot-spotów według województw")
voiv_geojson = load_voiv_geojson()
woj_counts = (
    df_filtered[df_filtered["teryt_2dig"] != ""]
    .groupby("teryt_2dig", as_index=False)
    .agg(liczba_przetargow=(count_col, "count"))
)
counts_map = dict(zip(woj_counts["teryt_2dig"], woj_counts["liczba_przetargow"]))
fig_map = render_hotspot_map_matplotlib(voiv_geojson, counts_map, period_label)
st.pyplot(fig_map, width="stretch")

with st.expander("Podgląd przefiltrowanych ogłoszeń"):
    preview_cols = [
        c
        for c in [
            "pub_date",
            "bzpNumber",
            "product_category",
            "cpvCode",
            "organizationName",
            "city_clean",
            "wojewodztwo",
            "orderObject",
        ]
        if c in df_filtered.columns
    ]
    st.dataframe(df_filtered[preview_cols].head(100), width="stretch")