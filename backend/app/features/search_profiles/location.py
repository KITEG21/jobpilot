"""Where a posting can be done, and whether that fits where a search profile looks.

Places form a hierarchy: city -> state -> country -> regions (LATAM inside the Americas, Europe inside EMEA, all inside
the world). A posting fits a profile when:
1. one of its places lies inside one of the profile's areas ("São Paulo, Brazil" for "Brazil" or "LATAM"), or
2. it is remote or hires across a whole region, and the profile's area lies inside that region ("LATAM remote" for
   "Argentina"; "Worldwide" for anything).
"London (remote)" does not fit "LATAM": the place is named and it is elsewhere. When nothing in the text names a known
place ("Remote", an unknown town) the verdict is "unknown" and the posting is kept: only a confident mismatch drops it.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache

# --- the gazetteer -----------------------------------------------------------------------------------------------

# id: (parent regions, aliases)
REGIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "WORLD": ((), ("worldwide", "anywhere", "global", "globally", "world", "anywhere in the world", "international",
                   "todo el mundo", "mundial", "internacional", "remote global", "cualquier lugar", "qualquer lugar", "mundo", "all countries",
                   "any location", "any country", "весь мир", "remote anywhere")),
    "AMERICAS": (("WORLD",), ("americas", "the americas", "las americas", "as americas", "america", "amer")),
    "LATAM": (("AMERICAS",), ("latam", "lat am", "latin america", "latinoamerica", "latino america", "america latina",
                              "lac", "latin america and the caribbean", "south and central america", "hispanoamerica")),
    "SOUTH_AMERICA": (("LATAM",), ("south america", "sudamerica", "suramerica", "america do sul", "america del sur")),
    "CENTRAL_AMERICA": (("LATAM",), ("central america", "centroamerica", "centro america", "america central")),
    "CARIBBEAN": (("LATAM",), ("caribbean", "caribe")),
    "NORTH_AMERICA": (("AMERICAS",), ("north america", "norteamerica", "norte america", "america do norte")),
    "EMEA": (("WORLD",), ("emea",)),
    "EUROPE": (("EMEA",), ("europe", "europa", "eu", "european union", "union europea", "eea", "uniao europeia")),
    "MIDDLE_EAST": (("EMEA",), ("middle east", "mena", "oriente medio", "oriente medio y norte de africa")),
    "AFRICA": (("EMEA",), ("africa",)),
    "APAC": (("WORLD",), ("apac", "asia pacific", "asia-pacific", "asia", "oceania", "asia y pacifico")),
}

# ISO2 | ISO3 | regions | names (the first is the label)
_COUNTRIES = """
AR|ARG|SOUTH_AMERICA|Argentina
BO|BOL|SOUTH_AMERICA|Bolivia
BR|BRA|SOUTH_AMERICA|Brazil,Brasil
CL|CHL|SOUTH_AMERICA|Chile
CO|COL|SOUTH_AMERICA|Colombia
EC|ECU|SOUTH_AMERICA|Ecuador
GY|GUY|SOUTH_AMERICA|Guyana
PY|PRY|SOUTH_AMERICA|Paraguay
PE|PER|SOUTH_AMERICA|Peru
SR|SUR|SOUTH_AMERICA|Suriname
UY|URY|SOUTH_AMERICA|Uruguay
VE|VEN|SOUTH_AMERICA|Venezuela
BZ|BLZ|CENTRAL_AMERICA|Belize
CR|CRI|CENTRAL_AMERICA|Costa Rica
SV|SLV|CENTRAL_AMERICA|El Salvador
GT|GTM|CENTRAL_AMERICA|Guatemala
HN|HND|CENTRAL_AMERICA|Honduras
NI|NIC|CENTRAL_AMERICA|Nicaragua
PA|PAN|CENTRAL_AMERICA|Panama
MX|MEX|LATAM,NORTH_AMERICA|Mexico
CU|CUB|CARIBBEAN|Cuba
DO|DOM|CARIBBEAN|Dominican Republic,Republica Dominicana
PR|PRI|CARIBBEAN|Puerto Rico
JM|JAM|CARIBBEAN|Jamaica
TT|TTO|CARIBBEAN|Trinidad and Tobago
HT|HTI|CARIBBEAN|Haiti
LC|LCA|CARIBBEAN|Saint Lucia
AG|ATG|CARIBBEAN|Antigua and Barbuda
US|USA|NORTH_AMERICA|United States,United States of America,USA,U.S.,U.S.A.,Estados Unidos,EEUU,EE.UU.,EUA
CA|CAN|NORTH_AMERICA|Canada
GB|GBR|EUROPE|United Kingdom,UK,U.K.,Great Britain,England,Scotland,Wales,Northern Ireland,Reino Unido,Inglaterra
IE|IRL|EUROPE|Ireland,Irlanda
DE|DEU|EUROPE|Germany,Deutschland,Alemania,Alemanha
FR|FRA|EUROPE|France,Francia,Franca
ES|ESP|EUROPE|Spain,Espana,Espanha
PT|PRT|EUROPE|Portugal
IT|ITA|EUROPE|Italy,Italia
NL|NLD|EUROPE|Netherlands,The Netherlands,Holland,Paises Bajos,Holanda
BE|BEL|EUROPE|Belgium,Belgica
LU|LUX|EUROPE|Luxembourg
CH|CHE|EUROPE|Switzerland,Suiza,Suica
AT|AUT|EUROPE|Austria
DK|DNK|EUROPE|Denmark,Dinamarca
SE|SWE|EUROPE|Sweden,Suecia
NO|NOR|EUROPE|Norway,Noruega
FI|FIN|EUROPE|Finland,Finlandia
IS|ISL|EUROPE|Iceland
PL|POL|EUROPE|Poland,Polska,Polonia
CZ|CZE|EUROPE|Czechia,Czech Republic
SK|SVK|EUROPE|Slovakia
HU|HUN|EUROPE|Hungary
RO|ROU|EUROPE|Romania
BG|BGR|EUROPE|Bulgaria
GR|GRC|EUROPE|Greece,Grecia
HR|HRV|EUROPE|Croatia
SI|SVN|EUROPE|Slovenia
RS|SRB|EUROPE|Serbia
BA|BIH|EUROPE|Bosnia and Herzegovina,Bosnia
ME|MNE|EUROPE|Montenegro
MK|MKD|EUROPE|North Macedonia
AL|ALB|EUROPE|Albania
EE|EST|EUROPE|Estonia
LV|LVA|EUROPE|Latvia
LT|LTU|EUROPE|Lithuania
UA|UKR|EUROPE|Ukraine
MD|MDA|EUROPE|Moldova
BY|BLR|EUROPE|Belarus
CY|CYP|EUROPE|Cyprus
MT|MLT|EUROPE|Malta
MC|MCO|EUROPE|Monaco
SM|SMR|EUROPE|San Marino
RU|RUS|EUROPE|Russia
TR|TUR|EUROPE,MIDDLE_EAST|Turkey,Turkiye
AE|ARE|MIDDLE_EAST|United Arab Emirates,UAE
SA|SAU|MIDDLE_EAST|Saudi Arabia
QA|QAT|MIDDLE_EAST|Qatar
KW|KWT|MIDDLE_EAST|Kuwait
BH|BHR|MIDDLE_EAST|Bahrain
OM|OMN|MIDDLE_EAST|Oman
IL|ISR|MIDDLE_EAST|Israel
JO|JOR|MIDDLE_EAST|Jordan
LB|LBN|MIDDLE_EAST|Lebanon
EG|EGY|MIDDLE_EAST,AFRICA|Egypt
ZA|ZAF|AFRICA|South Africa
NG|NGA|AFRICA|Nigeria
KE|KEN|AFRICA|Kenya
GH|GHA|AFRICA|Ghana
MA|MAR|AFRICA|Morocco
TN|TUN|AFRICA|Tunisia
DZ|DZA|AFRICA|Algeria
ET|ETH|AFRICA|Ethiopia
RW|RWA|AFRICA|Rwanda
SN|SEN|AFRICA|Senegal
UG|UGA|AFRICA|Uganda
TZ|TZA|AFRICA|Tanzania
AO|AGO|AFRICA|Angola
MZ|MOZ|AFRICA|Mozambique
CI|CIV|AFRICA|Cote d'Ivoire,Ivory Coast
CM|CMR|AFRICA|Cameroon
NA|NAM|AFRICA|Namibia
BW|BWA|AFRICA|Botswana
MU|MUS|AFRICA|Mauritius
MG|MDG|AFRICA|Madagascar
IN|IND|APAC|India
PK|PAK|APAC|Pakistan
BD|BGD|APAC|Bangladesh
LK|LKA|APAC|Sri Lanka
NP|NPL|APAC|Nepal
CN|CHN|APAC|China
HK|HKG|APAC|Hong Kong
TW|TWN|APAC|Taiwan
JP|JPN|APAC|Japan
KR|KOR|APAC|South Korea,Korea,Republic of Korea
SG|SGP|APAC|Singapore
MY|MYS|APAC|Malaysia
ID|IDN|APAC|Indonesia
PH|PHL|APAC|Philippines
TH|THA|APAC|Thailand
VN|VNM|APAC|Vietnam,Viet Nam
KH|KHM|APAC|Cambodia
MN|MNG|APAC|Mongolia
BN|BRN|APAC|Brunei,Brunei Darussalam
AU|AUS|APAC|Australia
NZ|NZL|APAC|New Zealand
UZ|UZB|APAC|Uzbekistan
KZ|KAZ|APAC|Kazakhstan
"""

# States and provinces: country | code | names
_STATES = """
BR|AC|Acre
BR|AL|Alagoas
BR|AP|Amapa
BR|AM|Amazonas
BR|BA|Bahia
BR|CE|Ceara
BR|DF|Distrito Federal,Federal District
BR|ES|Espirito Santo
BR|GO|Goias
BR|MA|Maranhao
BR|MT|Mato Grosso
BR|MS|Mato Grosso do Sul
BR|MG|Minas Gerais
BR|PA|Para
BR|PB|Paraiba
BR|PR|Parana
BR|PE|Pernambuco
BR|PI|Piaui
BR|RJ|Rio de Janeiro State,State of Rio de Janeiro
BR|RN|Rio Grande do Norte
BR|RS|Rio Grande do Sul
BR|RO|Rondonia
BR|RR|Roraima
BR|SC|Santa Catarina
BR|SP|Sao Paulo State,State of Sao Paulo
BR|SE|Sergipe
BR|TO|Tocantins
US|AL|Alabama
US|AK|Alaska
US|AZ|Arizona
US|AR|Arkansas
US|CA|California
US|CO|Colorado
US|CT|Connecticut
US|DE|Delaware
US|FL|Florida
US|GA|Georgia
US|HI|Hawaii
US|ID|Idaho
US|IL|Illinois
US|IN|Indiana
US|IA|Iowa
US|KS|Kansas
US|KY|Kentucky
US|LA|Louisiana
US|ME|Maine
US|MD|Maryland
US|MA|Massachusetts
US|MI|Michigan
US|MN|Minnesota
US|MS|Mississippi
US|MO|Missouri
US|MT|Montana
US|NE|Nebraska
US|NV|Nevada
US|NH|New Hampshire
US|NJ|New Jersey
US|NM|New Mexico
US|NY|New York State
US|NC|North Carolina
US|ND|North Dakota
US|OH|Ohio
US|OK|Oklahoma
US|OR|Oregon
US|PA|Pennsylvania
US|RI|Rhode Island
US|SC|South Carolina
US|SD|South Dakota
US|TN|Tennessee
US|TX|Texas
US|UT|Utah
US|VT|Vermont
US|VA|Virginia
US|WA|Washington State
US|WV|West Virginia
US|WI|Wisconsin
US|WY|Wyoming
US|DC|District of Columbia,Washington DC,Washington D.C.
CA|ON|Ontario
CA|QC|Quebec
CA|BC|British Columbia
CA|AB|Alberta
CA|MB|Manitoba
CA|SK|Saskatchewan
CA|NS|Nova Scotia
CA|NB|New Brunswick
MX|CDMX|Ciudad de Mexico,Mexico City,CDMX,Distrito Federal Mexico
MX|JAL|Jalisco
MX|NLE|Nuevo Leon
MX|CHH|Chihuahua
MX|PUE|Puebla
MX|VER|Veracruz
MX|YUC|Yucatan
MX|QRO|Queretaro
MX|GUA|Guanajuato
MX|BCN|Baja California
MX|COA|Coahuila
MX|SON|Sonora
MX|EMX|Estado de Mexico,State of Mexico
AR|BA|Buenos Aires Province,Provincia de Buenos Aires
AR|CBA|Cordoba Province
AR|MZA|Mendoza Province
AR|SF|Santa Fe Province
AR|NQN|Neuquen
AR|ER|Entre Rios
CO|ANT|Antioquia
CO|DC|Bogota D.C.,Distrito Capital,Capital District
CO|VAC|Valle del Cauca
CL|RM|Santiago Metropolitan Region,Region Metropolitana
"""

# Cities: country | names (the metropolitan area forms are normalized away)
_CITIES = """
BR|Sao Paulo,Rio de Janeiro,Belo Horizonte,Curitiba,Florianopolis,Porto Alegre,Recife,Brasilia,Campinas,Joinville,Blumenau,Salvador,Fortaleza,Manaus,Goiania,Barueri,Sao Bernardo do Campo,Santo Andre,Osasco,Jaragua do Sul,Indaiatuba,Sorocaba,Ribeirao Preto,Sao Jose dos Campos,Uberlandia,Londrina,Maringa,Vitoria,Natal,Joao Pessoa,Maceio,Belem,Itajai,Chapeco,Criciuma,Niteroi,Santos,Jundiai
AR|Buenos Aires,Ciudad Autonoma de Buenos Aires,CABA,Capital Federal,Buenos Aires Autonomous City,Cordoba,Rosario,Mendoza,Ciudad de Mendoza,La Plata,Mar del Plata,Quilmes,Tucuman,Neuquen
CL|Santiago,Santiago Centro,Las Condes,Providencia,Valparaiso,Vina del Mar,Concepcion
CO|Bogota,Medellin,Cali,Barranquilla,Cartagena,Bucaramanga
PE|Lima,Arequipa
UY|Montevideo
EC|Quito,Guayaquil
VE|Caracas
PY|Asuncion
BO|La Paz,Santa Cruz de la Sierra
MX|Guadalajara,Monterrey,Puebla,Queretaro,Tijuana,Merida,Leon,Cancun,Torreon,Toluca,Zapopan,Aguascalientes,Hermosillo,Saltillo,Culiacan
CR|San Jose Costa Rica
PA|Panama City,Ciudad de Panama
GT|Guatemala City
DO|Santo Domingo
US|New York,New York City,NYC,San Francisco,Los Angeles,Seattle,Austin,Boston,Chicago,Denver,Miami,Atlanta,Dallas,Houston,San Diego,San Jose,Portland,Philadelphia,Washington,Bellevue,Redmond,Palo Alto,Mountain View,Sunnyvale,Menlo Park,Long Island City,Brooklyn,Raleigh,Salt Lake City,Phoenix,Pittsburgh,Minneapolis,Detroit,Nashville
CA|Toronto,Vancouver,Montreal,Ottawa,Calgary,Waterloo,Edmonton,Halifax
GB|London,Manchester,Edinburgh,Bristol,Cambridge,Oxford,Glasgow,Leeds,Birmingham,Belfast
IE|Dublin,Cork
DE|Berlin,Munich,Munchen,Hamburg,Frankfurt,Cologne,Koln,Stuttgart,Dusseldorf
FR|Paris,Lyon,Toulouse,Nantes,Lille,Bordeaux
ES|Madrid,Barcelona,Valencia,Malaga,Sevilla,Seville,Bilbao
PT|Lisbon,Lisboa,Porto,Braga,Coimbra
IT|Milan,Milano,Rome,Roma,Turin,Torino
NL|Amsterdam,Rotterdam,Utrecht,Eindhoven,The Hague
BE|Brussels,Antwerp,Ghent
CH|Zurich,Geneva,Lausanne,Basel
AT|Vienna,Wien
DK|Copenhagen,Aarhus
SE|Stockholm,Gothenburg,Malmo
NO|Oslo
FI|Helsinki
PL|Warsaw,Warszawa,Krakow,Wroclaw,Gdansk,Poznan,Lodz
CZ|Prague,Praha,Brno
HU|Budapest
RO|Bucharest,Cluj-Napoca,Cluj
BG|Sofia
GR|Athens
LT|Vilnius,Kaunas
LV|Riga
EE|Tallinn
UA|Kyiv,Kiev,Lviv,Kharkiv
RS|Belgrade,Novi Sad
HR|Zagreb
TR|Istanbul,Ankara
AE|Dubai,Abu Dhabi
IL|Tel Aviv
IN|Bangalore,Bengaluru,Hyderabad,Pune,Chennai,Mumbai,Delhi,New Delhi,Gurgaon,Gurugram,Noida,Kolkata
SG|Singapore
JP|Tokyo,Osaka
KR|Seoul
CN|Shanghai,Beijing,Shenzhen
HK|Hong Kong
PH|Manila
VN|Ho Chi Minh City,Hanoi
AU|Sydney,Melbourne,Brisbane,Perth
NZ|Auckland,Wellington
ZA|Cape Town,Johannesburg
NG|Lagos
KE|Nairobi
EG|Cairo
"""


# Letters that NFKD does not split into a base letter and an accent ("Wrocław")
_FOLD = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe", "ı": "i"})


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").casefold().translate(_FOLD))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s.'-]", " ", text).split())


@dataclass
class _Gazetteer:
    parents: dict[str, tuple[str, ...]] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)  # normalized name -> place id
    iso: dict[str, str] = field(default_factory=dict)  # "br", "bra" -> country id
    state_codes: dict[str, set[str]] = field(default_factory=dict)  # "sc" -> {"BR-SC", "US-SC"}


@cache
def _gazetteer() -> _Gazetteer:
    g = _Gazetteer()
    for rid, (parents, aliases) in REGIONS.items():
        g.parents[rid] = parents
        g.labels[rid] = {"WORLD": "Worldwide", "LATAM": "LATAM", "EMEA": "EMEA", "APAC": "APAC"}.get(rid, rid.replace("_", " ").title())
        for a in (rid.replace("_", " "), *aliases):
            g.names.setdefault(norm(a), rid)
    for line in _COUNTRIES.strip().splitlines():
        iso2, iso3, regions, names = line.split("|")
        cid = f"C:{iso2}"
        g.parents[cid] = tuple(regions.split(","))
        g.labels[cid] = names.split(",")[0]
        for n in names.split(","):
            g.names[norm(n)] = cid
        g.iso[iso2.lower()] = g.iso[iso3.lower()] = cid
    for line in _STATES.strip().splitlines():
        country, code, names = line.split("|")
        sid = f"S:{country}-{code}"
        g.parents[sid] = (f"C:{country}",)
        g.labels[sid] = names.split(",")[0]
        for n in names.split(","):
            g.names.setdefault(norm(n), sid)
        g.state_codes.setdefault(code.lower(), set()).add(sid)
    for line in _CITIES.strip().splitlines():
        country, names = line.split("|")
        for n in names.split(","):
            key = norm(n)
            tid = f"T:{country}-{key}"
            g.parents[tid] = (f"C:{country}",)
            g.labels[tid] = n
            g.names.setdefault(key, tid)
    return g


@cache
def ancestors(pid: str) -> frozenset[str]:
    out: set[str] = set()
    for parent in _gazetteer().parents.get(pid, ()):
        out |= {parent, *ancestors(parent)}
    return frozenset(out)


def within(inner: str, outer: str) -> bool:
    return inner == outer or outer in ancestors(inner)


def is_region(pid: str) -> bool:
    return pid in REGIONS


def label(pid: str) -> str:
    return _gazetteer().labels.get(pid, pid)


# --- reading a location text -----------------------------------------------------------------------------------

REMOTE = re.compile(r"\b(remote|remoto|remota|remotely|home ?office|teletrabajo|teletrabalho|trabajo remoto|work from home|wfh|"
                    r"anywhere|distributed|fully remote|100% remote)\b", re.IGNORECASE)
HYBRID = re.compile(r"\b(hybrid|hibrido|híbrido|hibrida|híbrida|semi-?presencial)\b", re.IGNORECASE)
ONSITE = re.compile(r"\b(on-?site|in-?office|presencial|in person)\b", re.IGNORECASE)
# Words around a place name that are not part of it (never "de" or "grande": "Rio de Janeiro", "Rio Grande do Sul")
_NOISE = re.compile(r"\b(remote|remoto|remota|remotely|hybrid|hibrido|hibrida|on-?site|presencial|home ?office|fully|full|"
                    r"100%|only|based|greater|metropolitan area|metropolitan region|metro area|area|region-restricted|"
                    r"restricted|todo|toda|todos|within|work from|wfh|multiple states|anywhere in)\b", re.IGNORECASE)


def _tokens(place: str) -> list[str]:
    parts = re.split(r",|\s[-–—·|/]\s|[()\[\]]|·", place)
    out = []
    for part in parts:
        cleaned = " ".join(_NOISE.sub(" ", norm(part)).split()).strip(" .-'")
        if cleaned:
            out.append(cleaned)
    return out


def _specific(places: set[str]) -> set[str]:
    return {p for p in places if not any(q != p and within(q, p) for q in places)}


def _resolve(tokens: list[str], reduce: bool = True) -> set[str]:
    g = _gazetteer()
    found = {g.names[t] for t in tokens if t in g.names}
    if not found and tokens:
        codes = [t for t in tokens if len(t) in (2, 3) and t.isalpha()]
        if len(tokens) >= 3 and len(codes) == len(tokens):
            # A list of country codes: "BR, CR, BZ, SV, GT"
            found = {g.iso[t] for t in codes if t in g.iso}
        else:
            # Codes only when no name settled it: "Austin, TX", "Sao Paulo, SP", "BR"
            last = tokens[-1]
            if last in codes:
                states = g.state_codes.get(last, set()) if len(tokens) > 1 else set()
                if len(states) == 1:
                    found = set(states)
                elif not states and last in g.iso:
                    found = {g.iso[last]}
    # The most specific places: "Joinville, Santa Catarina, Brazil" is Joinville, not also Brazil
    return _specific(found) if reduce else found


@dataclass
class Where:
    places: set[str]
    remote: bool
    hybrid: bool
    onsite: bool

    def describe(self) -> str:
        return ", ".join(sorted(label(p) for p in self.places)) or "unknown"


def parse(text: str | None, extra: dict | None = None, reduce: bool = True) -> Where:
    """The places a location text (and a portal's structured extras) name, and the work mode it states. `reduce`
    keeps only the most specific of nested places (a posting's city); a profile's areas are a union and keep all."""
    text = str(text or "")
    g = _gazetteer()
    places: set[str] = set()
    for place in re.split(r";|\n|\s+/\s+|\s+\|\s+", text):
        tokens = _tokens(place)
        resolved = _resolve(tokens, reduce)
        if not resolved and tokens:
            # "Remote US", "Brazil Remote", "Todo Brasil": the place inside a longer token (names only, never codes)
            words = norm(place).split()
            for size in (3, 2, 1):
                for i in range(len(words) - size + 1):
                    if hit := g.names.get(" ".join(words[i:i + size])):
                        resolved.add(hit)
                if resolved:
                    break
        places |= resolved
    extra = extra or {}
    for value in [*(extra.get("countries") or []), *(extra.get("regions") or [])]:
        key = norm(value)
        if key in g.iso:
            places.add(g.iso[key])
        elif key in g.names:
            places.add(g.names[key])
        elif key == "na":
            places.add("NORTH_AMERICA")
    if reduce:
        places = _specific(places)
    mode = " ".join(str(extra.get(k) or "") for k in ("remoteModality", "work_mode", "modality")).casefold()
    # getonbrd's remoteModality: fully_remote | remote_local | temporarily_remote | hybrid | no_remote
    remote = bool(REMOTE.search(text)) or bool(re.search(r"(?<!no_)remote", mode)) or extra.get("remote") is True
    hybrid = bool(HYBRID.search(text)) or "hybrid" in mode
    onsite = bool(ONSITE.search(text)) or "no_remote" in mode or "onsite" in mode or "on_site" in mode
    if remote:
        onsite = False
    return Where(places, remote, hybrid, onsite)


# --- the verdict -----------------------------------------------------------------------------------------------


@dataclass
class Verdict:
    fits: bool | None  # None = cannot tell (kept)
    reason: str = ""


def profile_areas(location: str | None) -> set[str]:
    """"Brazil, Joinville, LATAM" is all three: a posting anywhere in their union fits."""
    return parse(location, reduce=False).places


def check(job_location: str | None, areas: set[str], extra: dict | None = None, remote_only: bool = False,
          profile_label: str = "") -> Verdict:
    where = parse(job_location, extra)
    shown = " ".join(str(job_location or where.describe()).split())
    shown = shown if len(shown) <= 80 else f"{shown[:77]}…"
    if remote_only and not where.remote and (where.hybrid or where.onsite):
        return Verdict(False, f"{'hybrid' if where.hybrid else 'on-site'} ({shown}) and the profile is remote only")
    if not areas:
        return Verdict(True)
    if not where.places:
        return Verdict(None, "the location names no known place")
    for place in where.places:
        if any(within(place, area) for area in areas):
            return Verdict(True, f"{label(place)} is inside {profile_label or 'the profile area'}")
        if (where.remote or is_region(place)) and any(within(area, place) for area in areas):
            return Verdict(True, f"hires remotely across {label(place)}")
    return Verdict(False, f"{shown} is outside {profile_label or ', '.join(sorted(label(a) for a in areas))}")
