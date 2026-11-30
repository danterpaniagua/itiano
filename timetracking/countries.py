"""Countries a user can pick for their holidays (v6.1.0). Extend this list to offer more; holidays for every country
except AR come from Nager.Date (see holidays.py). An empty country means "no holidays: only the weekly schedule"."""
DEFAULT_COUNTRY = 'AR'

COUNTRIES = [
    ('AR', 'Argentina'),
    ('PY', 'Paraguay'),
    ('UY', 'Uruguay'),
    ('CL', 'Chile'),
    ('BR', 'Brasil'),
    ('BO', 'Bolivia'),
    ('PE', 'Perú'),
    ('CO', 'Colombia'),
    ('MX', 'México'),
    ('ES', 'España'),
    ('US', 'EE.UU.'),
]
CODES = {code for code, _ in COUNTRIES}
NAMES = dict(COUNTRIES)


def country_name(code):
    return NAMES.get(code, code or 'None')


def normalize_region(text):
    """Region comparison key: case- and accent-insensitive, surrounding spaces ignored ("Córdoba" == "cordoba")."""
    import unicodedata
    decomposed = unicodedata.normalize('NFKD', (text or '').strip())
    return ''.join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


# Selectable regions per country (v6.1.0): a dropdown avoids typos. Add a country or a region here to offer it. A user's
# region and a custom holiday's region are stored with the canonical spelling below.
REGIONS = {
    'AR': [
        'Buenos Aires', 'Catamarca', 'Chaco', 'Chubut', 'Ciudad Autónoma de Buenos Aires', 'Córdoba', 'Corrientes',
        'Entre Ríos', 'Formosa', 'Jujuy', 'La Pampa', 'La Rioja', 'Mendoza', 'Misiones', 'Neuquén', 'Río Negro', 'Salta',
        'San Juan', 'San Luis', 'Santa Cruz', 'Santa Fe', 'Santiago del Estero', 'Tierra del Fuego', 'Tucumán',
    ],
}


def regions_for(country):
    return REGIONS.get(country, [])


def canonical_region(country, text):
    """The canonical spelling of `text` for `country` (case / accents ignored), '' for an empty value, None if it is
    not one of the country's regions."""
    if not (text or '').strip():
        return ''
    wanted = normalize_region(text)
    for region in regions_for(country):
        if normalize_region(region) == wanted:
            return region
    return None
