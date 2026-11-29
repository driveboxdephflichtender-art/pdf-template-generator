import os
import io
import random
import datetime
import json
import base64
import re
import hashlib
import barcode
from barcode.writer import ImageWriter
from flask import Flask, render_template, request, send_file, jsonify
from xhtml2pdf import pisa

app = Flask(__name__)
app.config['SECRET_KEY'] = os.urandom(24).hex()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USED_DATES_FILE = os.path.join(BASE_DIR, 'used_dates.json')
LOGO_PATH = os.path.join(BASE_DIR, 'static', 'images', 'mediamarkt_logo.png')
AMAZON_LOGO_PATH = os.path.join(BASE_DIR, 'static', 'images', 'amazon_logo.png')
MULLER_LOGO_PATH = os.path.join(BASE_DIR, 'static', 'images', 'muller_logo.png')

# Load logos as base64
with open(LOGO_PATH, 'rb') as f:
    MEDIAMARKT_LOGO_B64 = base64.b64encode(f.read()).decode()

with open(AMAZON_LOGO_PATH, 'rb') as f:
    AMAZON_LOGO_B64 = base64.b64encode(f.read()).decode()

with open(MULLER_LOGO_PATH, 'rb') as f:
    MULLER_LOGO_B64 = base64.b64encode(f.read()).decode()

# ========================================================
# USED DATES PERSISTENCE
# ========================================================
def load_used_dates():
    if os.path.exists(USED_DATES_FILE):
        with open(USED_DATES_FILE, 'r') as f:
            return set(json.load(f))
    return set()

def save_used_dates(dates):
    with open(USED_DATES_FILE, 'w') as f:
        json.dump(list(dates), f)

# ========================================================
# ACCESSORIES DATABASE (imported from accessories_db.py)
# ========================================================
from accessories_db import ACCESSORIES_DB


# ========================================================
# GENERATION HELPERS
# ========================================================

def generate_order_date():
    used = load_used_dates()
    today = datetime.date.today()
    start = today - datetime.timedelta(days=90)

    candidates = []
    d = start
    while d <= today:
        if d.weekday() < 5:
            ds = d.strftime('%Y-%m-%d')
            if ds not in used:
                candidates.append(d)
        d += datetime.timedelta(days=1)

    if not candidates:
        used.clear()
        save_used_dates(used)
        return generate_order_date()

    chosen = random.choice(candidates)
    used.add(chosen.strftime('%Y-%m-%d'))
    save_used_dates(used)
    return chosen


def get_order_date(data):
    """Use custom date from UI if provided, otherwise generate random."""
    custom = data.get('order_date', '').strip()
    if custom:
        try:
            return datetime.datetime.strptime(custom, '%Y-%m-%d').date()
        except ValueError:
            pass
    return generate_order_date()


GERMAN_MONTHS = {
    1: 'Jänner', 2: 'Februar', 3: 'März', 4: 'April',
    5: 'Mai', 6: 'Juni', 7: 'Juli', 8: 'August',
    9: 'September', 10: 'Oktober', 11: 'November', 12: 'Dezember'
}

def format_date_german(d):
    return f"{d.day}. {GERMAN_MONTHS[d.month]} {d.year}"


def format_euro(amount):
    amount = round(amount, 2)
    cents = round((amount % 1) * 100)
    integer = int(amount)
    if integer >= 1000:
        int_str = f"{integer:,}".replace(",", ".")
    else:
        int_str = str(integer)
    if cents == 0:
        return f"\u20ac {int_str},\u2013"
    return f"\u20ac {int_str},{cents:02d}"


def generate_bestellnummer():
    return str(random.randint(82000000, 89999999))


def generate_mediamarkt_id():
    return f"98{random.randint(10000000000000, 99999999999999)}"


def generate_artikel_nr():
    return str(random.randint(1000000, 2999999))


def pick_nice_price(low, high):
    base = random.randint(low, high)
    endings = [0.99, 0.95, 0.00, 0.49, 0.90]
    weights = [50, 10, 30, 5, 5]
    ending = random.choices(endings, weights=weights, k=1)[0]
    return round(base + ending - (base % 1), 2)


def detect_category(product_name):
    name_low = product_name.lower()
    checks = [
        # Apple devices
        ('iphone', 'iphone'),
        ('macbook', 'macbook'), ('mac book', 'macbook'), ('imac', 'macbook'), ('mac mini', 'macbook'), ('mac studio', 'macbook'),
        ('ipad', 'ipad'),
        ('airpods', 'iphone'),
        ('apple watch', 'watch'), ('watch series', 'watch'), ('watch ultra', 'watch'),
        # Samsung devices
        ('galaxy tab', 'tablet_samsung'),
        ('galaxy s2', 'samsung'), ('galaxy s', 'samsung'), ('galaxy z', 'samsung'), ('galaxy a', 'samsung'),
        ('galaxy watch', 'watch'), ('galaxy ring', 'samsung'),
        ('samsung', 'samsung'),
        # Action cameras
        ('gopro', 'gopro'), ('hero1', 'gopro'), ('hero 1', 'gopro'),
        ('insta360', 'insta360'), ('insta 360', 'insta360'),
        # Drones
        ('dji', 'drone'), ('drohne', 'drone'), ('drone', 'drone'), ('mavic', 'drone'),
        # Consoles
        ('playstation', 'playstation'), ('ps5', 'playstation'), ('ps4', 'playstation'),
        ('xbox', 'xbox'),
        ('nintendo', 'nintendo'), ('switch', 'nintendo'),
        # Home appliances
        ('dyson', 'dyson'),
        ('philips hue', 'smart_home'), ('echo dot', 'smart_home'), ('echo show', 'smart_home'),
        ('echo pop', 'smart_home'), ('nest mini', 'smart_home'), ('nest hub', 'smart_home'),
        ('smart home', 'smart_home'), ('zigbee', 'smart_home'), ('homekit', 'smart_home'),
        # Robot vacuums
        ('roborock', 'vacuum_robot'), ('roomba', 'vacuum_robot'), ('ecovacs', 'vacuum_robot'),
        ('dreame', 'vacuum_robot'), ('saugroboter', 'vacuum_robot'), ('staubsaugerroboter', 'vacuum_robot'),
        # Cameras
        ('alpha', 'sony_camera'), ('sony a7', 'sony_camera'), ('ilce-', 'sony_camera'),
        ('sony zv', 'sony_camera'), ('sony a6', 'sony_camera'),
        # Audio
        ('kopfhörer', 'headphones'), ('headphone', 'headphones'), ('noise cancelling', 'headphones'),
        ('wh-1000', 'headphones'), ('wf-1000', 'headphones'), ('quietcomfort', 'headphones'),
        ('airpods max', 'headphones'), ('over-ear', 'headphones'),
        ('bluetooth lautsprecher', 'speaker'), ('bluetooth-lautsprecher', 'speaker'),
        ('tragbarer lautsprecher', 'speaker'), ('jbl flip', 'speaker'), ('jbl charge', 'speaker'),
        ('jbl xtreme', 'speaker'), ('jbl go', 'speaker'), ('jbl clip', 'speaker'),
        ('marshall emberton', 'speaker'), ('marshall willen', 'speaker'), ('marshall stanmore', 'speaker'),
        ('sonos roam', 'speaker'), ('sonos era', 'speaker'), ('soundlink', 'speaker'),
        ('ue boom', 'speaker'), ('megaboom', 'speaker'),
        # Watches
        ('garmin', 'watch'), ('fenix', 'watch'), ('smartwatch', 'watch'),
        # TV
        ('fernseher', 'tv'), ('smart tv', 'tv'), ('oled tv', 'tv'), ('qled tv', 'tv'),
        ('oled', 'tv'), ('qled', 'tv'), ('neo qled', 'tv'),
        # E-Reader
        ('kindle', 'e_reader'), ('e-reader', 'e_reader'), ('tolino', 'e_reader'),
        # Printers
        ('drucker', 'printer'), ('printer', 'printer'), ('pixma', 'printer'),
        ('deskjet', 'printer'), ('envy', 'printer'), ('officejet', 'printer'), ('ecotank', 'printer'),
        # Monitors
        ('monitor', 'monitor'), ('bildschirm', 'monitor'), ('display 27', 'monitor'),
        ('display 32', 'monitor'), ('ultrawide', 'monitor'),
        # Routers
        ('fritz!box', 'router'), ('fritzbox', 'router'), ('router', 'router'),
        ('speedport', 'router'), ('mesh', 'router'),
        # Laptops
        ('laptop', 'laptop'), ('notebook', 'laptop'), ('thinkpad', 'laptop'),
        ('lenovo', 'laptop'), ('acer', 'laptop'), ('asus', 'laptop'), ('hp ', 'laptop'),
        ('rog strix', 'laptop'), ('pavilion', 'laptop'), ('swift go', 'laptop'),
        ('dell xps', 'laptop'), ('surface', 'laptop'), ('chromebook', 'laptop'),
        ('vivobook', 'laptop'), ('zenbook', 'laptop'), ('ideapad', 'laptop'),
    ]
    for keyword, category in checks:
        if keyword in name_low:
            return category
    return 'generic'


def generate_accessory(main_product_name, exclude_names=None):
    if exclude_names is None:
        exclude_names = set()
    category = detect_category(main_product_name)
    pool = ACCESSORIES_DB.get(category, ACCESSORIES_DB['generic'])
    available = [a for a in pool if a['name'] not in exclude_names]
    if not available:
        available = [a for a in ACCESSORIES_DB['generic'] if a['name'] not in exclude_names]
    if not available:
        return None
    acc = random.choice(available)
    low, high = acc['price_range']
    price = pick_nice_price(low, high)
    qty_low, qty_high = acc['qty_range']
    qty = random.randint(qty_low, qty_high)
    return {
        'name': acc['name'],
        'article_nr': generate_artikel_nr(),
        'quantity': qty,
        'unit_price': price,
        'serial': '',
    }


def should_add_shipping():
    return random.randint(1, 10) <= 2


def generate_shipping_cost():
    return random.choice([2.99, 3.99, 4.99, 5.99])


def generate_payment_method():
    return random.choices(
        ['Kreditkarte', 'PayPal', 'Klarna'],
        weights=[70, 20, 10],
        k=1
    )[0]


def generate_filename(products, order_date, billing_name, order_number, total):
    first_product = products[0]['name'] if products else 'Artikel'
    short_product = first_product.split()[0]
    if len(first_product.split()) > 1:
        product_word2 = first_product.split()[1]
    else:
        product_word2 = ''

    day = order_date.day
    month_names_short = {
        1: 'Jan', 2: 'Feb', 3: 'Mär', 4: 'Apr', 5: 'Mai', 6: 'Jun',
        7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Okt', 11: 'Nov', 12: 'Dez'
    }
    month_short = month_names_short[order_date.month]
    month_full = GERMAN_MONTHS[order_date.month]
    year = order_date.year
    year_short = str(year)[-2:]
    date_compact = f"{day:02d}{order_date.month:02d}{year}"
    name_parts = billing_name.strip().split() if billing_name.strip() else ['Kunde']
    last_name = name_parts[-1] if name_parts else 'Kunde'
    first_name = name_parts[0] if name_parts else 'Kunde'
    total_int = int(total)

    patterns = [
        f"{day}_{month_full}_{product_word2}",
        f"{short_product}_{product_word2}_{day}{month_short}",
        f"MediaMarkt_Rechnung_{date_compact}",
        f"{last_name}_Bestellung",
        f"Rechnung_{order_number}",
        f"{product_word2}_{total_int}EUR",
        f"MM_{day:02d}{order_date.month:02d}{year_short}",
        f"Bestellung_{short_product}_{day}{month_short}",
        f"Online_Bestellung_{random.randint(1000, 9999)}",
        f"{product_word2}_Kaufbeleg",
        f"{day}{month_short}_{total_int}EUR",
        f"mmarkt_{order_number}",
        f"{last_name}_{product_word2}",
        f"receipt_{date_compact}",
        f"Beleg_{order_number}",
        f"{first_name}_{short_product}_MediaMarkt",
        f"MM_{short_product}_{day}{month_short}{year_short}",
        f"{product_word2}_{last_name}_{day}{month_short}",
        f"Kauf_{date_compact}_{random.randint(100,999)}",
        f"MediaMarkt_{last_name}_{total_int}",
        f"{short_product}_{order_number[-4:]}",
        f"Onlinebestellung_{day}_{month_full[:3]}",
        f"Rechnung_MM_{day}{month_short}",
        f"{product_word2}_{year}_{month_short}",
        f"{last_name}_{date_compact}",
    ]

    chosen = random.choice(patterns)
    safe = re.sub(r'[^\w\-.]', '_', chosen)
    safe = re.sub(r'_+', '_', safe).strip('_')
    return f"{safe}.pdf"


FAKE_PDF_AUTHORS = [
    'Thomas Müller', 'Anna Weber', 'Michael Gruber', 'Sarah Fischer',
    'Daniel Steiner', 'Julia Wagner', 'Andreas Hofer', 'Lisa Berger',
    'Markus Huber', 'Laura Maier', 'Stefan Pichler', 'Katharina Reiter',
    'Christian Eder', 'Sandra Schwarz', 'Martin Bauer', 'Nicole Fuchs',
    'Wolfgang Moser', 'Barbara Leitner', 'Robert Winkler', 'Petra Lang',
    'Alexander Brunner', 'Maria Koller', 'Georg Haas', 'Eva Wimmer',
]

FAKE_PDF_LOCATIONS = [
    'Wien, AT', 'Graz, AT', 'Linz, AT', 'Salzburg, AT',
    'Innsbruck, AT', 'Klagenfurt, AT', 'Villach, AT', 'Wels, AT',
    'St. Pölten, AT', 'Dornbirn, AT', 'Bregenz, AT', 'Eisenstadt, AT',
]

FAKE_PDF_PRODUCERS = [
    'Microsoft Print to PDF', 'Google Chrome', 'Mozilla Firefox',
    'Adobe PDF Library 15.0', 'Adobe PDF Library 21.11.0',
    'macOS Version 14.2 Quartz PDFContext',
    'Microsoft: Print To PDF', 'Foxit PDF Editor 12.0',
    'LibreOffice 7.6', 'wkhtmltopdf 0.12.6',
]

FAKE_PDF_CREATORS = [
    'Microsoft Word', 'Google Docs', 'Pages', 'Adobe Acrobat',
    'Chrome', 'Firefox', 'Safari', 'Microsoft Edge',
    'LibreOffice Writer', 'Foxit Reader',
]


def generate_fake_pdf_date():
    """Generate a random PDF date string within the last 90 days."""
    days_ago = random.randint(0, 90)
    dt = datetime.datetime.now() - datetime.timedelta(days=days_ago)
    # Add random hour/minute/second
    dt = dt.replace(
        hour=random.randint(8, 22),
        minute=random.randint(0, 59),
        second=random.randint(0, 59),
    )
    # PDF date format: D:YYYYMMDDHHmmSS+HH'00'
    tz_offset = random.choice(["+01'00'", "+02'00'"])
    return f"D:{dt.strftime('%Y%m%d%H%M%S')}{tz_offset}"


def strip_pdf_metadata(pdf_bytes, owner_name='', owner_location=''):
    """Strip all original metadata, inject realistic metadata with random omissions."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")

        # First: clear ALL existing metadata completely
        doc.set_metadata({
            'format': '', 'title': '', 'author': '', 'subject': '',
            'keywords': '', 'creator': '', 'producer': '',
            'creationDate': '', 'modDate': '', 'trapped': '',
            'encryption': '',
        })
        doc.del_xml_metadata()

        # Use real name/location from the address, fallback to empty
        meta_author = owner_name.strip() if owner_name else ''
        meta_location = owner_location.strip() if owner_location else ''

        # Pick random producer/creator
        meta_producer = random.choice(FAKE_PDF_PRODUCERS)
        meta_creator = random.choice(FAKE_PDF_CREATORS)
        meta_date = generate_fake_pdf_date()

        # Randomly decide which fields to include (skip some ~30% of the time each)
        # This makes each PDF unique and unlinkable by pattern
        include_author = random.random() > 0.25      # ~75% chance
        include_producer = random.random() > 0.20     # ~80% chance
        include_creator = random.random() > 0.30      # ~70% chance
        include_dates = random.random() > 0.15        # ~85% chance
        include_location = random.random() > 0.35     # ~65% chance
        include_xmp = random.random() > 0.40          # ~60% chance

        # Sometimes use slightly different date for modDate vs creationDate
        if include_dates and random.random() > 0.5:
            # modDate a few minutes/hours later
            mod_offset = random.randint(60, 7200)  # 1 min to 2 hours
            base_dt = datetime.datetime.now() - datetime.timedelta(days=random.randint(0, 90))
            base_dt = base_dt.replace(
                hour=random.randint(8, 22),
                minute=random.randint(0, 59),
                second=random.randint(0, 59),
            )
            mod_dt = base_dt + datetime.timedelta(seconds=mod_offset)
            tz = random.choice(["+01'00'", "+02'00'"])
            meta_date = f"D:{base_dt.strftime('%Y%m%d%H%M%S')}{tz}"
            meta_mod_date = f"D:{mod_dt.strftime('%Y%m%d%H%M%S')}{tz}"
        else:
            meta_mod_date = meta_date

        doc.set_metadata({
            'author': meta_author if include_author else '',
            'producer': meta_producer if include_producer else '',
            'creator': meta_creator if include_creator else '',
            'creationDate': meta_date if include_dates else '',
            'modDate': meta_mod_date if include_dates else '',
            'title': '',
            'subject': meta_location if include_location else '',
            'keywords': '',
            'trapped': '',
        })

        # Inject XMP only sometimes, and with varied content
        if include_xmp:
            xmp_parts = []
            xmp_parts.append('<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>')
            xmp_parts.append('<x:xmpmeta xmlns:x="adobe:ns:meta/">')
            xmp_parts.append('  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">')
            xmp_parts.append('    <rdf:Description rdf:about=""')
            xmp_parts.append('      xmlns:dc="http://purl.org/dc/elements/1.1/"')
            xmp_parts.append('      xmlns:xmp="http://ns.adobe.com/xap/1.0/"')
            xmp_parts.append('      xmlns:pdf="http://ns.adobe.com/pdf/1.3/">')

            if include_author and meta_author:
                xmp_parts.append(f'      <dc:creator><rdf:Seq><rdf:li>{meta_author}</rdf:li></rdf:Seq></dc:creator>')
            if include_creator:
                xmp_parts.append(f'      <xmp:CreatorTool>{meta_creator}</xmp:CreatorTool>')
            if include_dates:
                xmp_parts.append(f'      <xmp:CreateDate>{meta_date}</xmp:CreateDate>')
                if random.random() > 0.3:
                    xmp_parts.append(f'      <xmp:ModifyDate>{meta_mod_date}</xmp:ModifyDate>')
            if include_producer:
                xmp_parts.append(f'      <pdf:Producer>{meta_producer}</pdf:Producer>')

            xmp_parts.append('    </rdf:Description>')
            xmp_parts.append('  </rdf:RDF>')
            xmp_parts.append('</x:xmpmeta>')
            xmp_parts.append('<?xpacket end="w"?>')

            doc.set_xml_metadata('\n'.join(xmp_parts))

        clean = doc.tobytes(garbage=4, deflate=True)
        doc.close()
        return clean
    except Exception:
        return pdf_bytes


def generate_barcode_b64(data_str):
    """Generate a Code128 barcode as base64 PNG string."""
    code128 = barcode.get('code128', data_str, writer=ImageWriter())
    buffer = io.BytesIO()
    code128.write(buffer, options={
        'write_text': False,
        'module_height': 4.0,
        'module_width': 0.33,
        'quiet_zone': 1,
    })
    buffer.seek(0)
    return base64.b64encode(buffer.read()).decode()


# ========================================================
# RECHNUNG (BARVERKAUF) SPECIFIC DATA
# ========================================================

MEDIAMARKT_STORES_AT = [
    # Wien
    {
        'code': 'A114',
        'name': 'MEDIAMARKT WIEN',
        'company': 'DONAUZENTRUM GMBH',
        'footer_name': 'MediaMarkt Wien Donauzentrum GmbH',
        'street': 'WAGRAMER STRASSE 94',
        'zip_city': '1220 WIEN',
        'ust_id': 'ATU65542406',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT22 1200 0528 4553 3403',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '349696b',
        'sitz': '1220 WIEN',
        'fil_nr': 848,
        'lg_nr': 6,
    },
    {
        'code': 'A108',
        'name': 'MEDIAMARKT WIEN',
        'company': 'STADLAU GMBH',
        'footer_name': 'MediaMarkt Wien Stadlau GmbH',
        'street': 'ERZHERZOG-KARL-STRASSE 124',
        'zip_city': '1220 WIEN',
        'ust_id': 'ATU63527289',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT41 1200 0528 4553 3410',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '318725b',
        'sitz': '1220 WIEN',
        'fil_nr': 852,
        'lg_nr': 6,
    },
    {
        'code': 'A107',
        'name': 'MEDIAMARKT WIEN',
        'company': 'MILLENNIUM CITY GMBH',
        'footer_name': 'MediaMarkt Wien Millennium City GmbH',
        'street': 'WEHLISTRASSE 66',
        'zip_city': '1200 WIEN',
        'ust_id': 'ATU63419734',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT37 1200 0528 4553 3434',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '314892b',
        'sitz': '1200 WIEN',
        'fil_nr': 845,
        'lg_nr': 6,
    },
    {
        'code': 'A109',
        'name': 'MEDIAMARKT WIEN',
        'company': 'WIEN MITTE GMBH',
        'footer_name': 'MediaMarkt Wien Mitte GmbH',
        'street': 'LANDSTRASSER HAUPTSTRASSE 1B',
        'zip_city': '1030 WIEN',
        'ust_id': 'ATU64318527',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT58 1200 0528 4553 3441',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '327614b',
        'sitz': '1030 WIEN',
        'fil_nr': 853,
        'lg_nr': 6,
    },
    {
        'code': 'A111',
        'name': 'MEDIAMARKT WIEN',
        'company': 'LUGNER CITY GMBH',
        'footer_name': 'MediaMarkt Wien Lugner City GmbH',
        'street': 'GABLENZGASSE 11',
        'zip_city': '1150 WIEN',
        'ust_id': 'ATU62895143',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT69 1200 0528 4553 3458',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '305418b',
        'sitz': '1150 WIEN',
        'fil_nr': 840,
        'lg_nr': 6,
    },
    # Graz
    {
        'code': 'A102',
        'name': 'MEDIAMARKT GRAZ',
        'company': 'SHOPPING CITY SEIERSBERG GMBH',
        'footer_name': 'MediaMarkt Graz Shopping City Seiersberg GmbH',
        'street': 'SHOPPING CITY SEIERSBERG 1',
        'zip_city': '8054 GRAZ',
        'ust_id': 'ATU61478356',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT84 1200 0528 4553 3465',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '291847b',
        'sitz': '8054 GRAZ',
        'fil_nr': 861,
        'lg_nr': 6,
    },
    # Linz
    {
        'code': 'A103',
        'name': 'MEDIAMARKT LINZ',
        'company': 'LENTIA CITY GMBH',
        'footer_name': 'MediaMarkt Linz Lentia City GmbH',
        'street': 'BLUETENSTRASSE 15',
        'zip_city': '4040 LINZ',
        'ust_id': 'ATU61423508',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT55 1200 0528 4553 3427',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '287413b',
        'sitz': '4040 LINZ',
        'fil_nr': 856,
        'lg_nr': 6,
    },
    # Salzburg
    {
        'code': 'A104',
        'name': 'MEDIAMARKT SALZBURG',
        'company': 'EUROPARK GMBH',
        'footer_name': 'MediaMarkt Salzburg Europark GmbH',
        'street': 'EUROPASTRASSE 1',
        'zip_city': '5018 SALZBURG',
        'ust_id': 'ATU62137489',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT92 1200 0528 4553 3472',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '298156b',
        'sitz': '5018 SALZBURG',
        'fil_nr': 858,
        'lg_nr': 6,
    },
    # Innsbruck
    {
        'code': 'A106',
        'name': 'MEDIAMARKT INNSBRUCK',
        'company': 'DEZ GMBH',
        'footer_name': 'MediaMarkt Innsbruck DEZ GmbH',
        'street': 'AMRASER-SEE-STRASSE 56A',
        'zip_city': '6020 INNSBRUCK',
        'ust_id': 'ATU63189274',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT15 1200 0528 4553 3489',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '308421b',
        'sitz': '6020 INNSBRUCK',
        'fil_nr': 855,
        'lg_nr': 6,
    },
    # Klagenfurt
    {
        'code': 'A110',
        'name': 'MEDIAMARKT KLAGENFURT',
        'company': 'CITY ARKADEN GMBH',
        'footer_name': 'MediaMarkt Klagenfurt City Arkaden GmbH',
        'street': 'ST. VEITER RING 20',
        'zip_city': '9020 KLAGENFURT',
        'ust_id': 'ATU64527831',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT28 1200 0528 4553 3496',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '321567b',
        'sitz': '9020 KLAGENFURT',
        'fil_nr': 863,
        'lg_nr': 6,
    },
    # St. Poelten
    {
        'code': 'A105',
        'name': 'MEDIAMARKT ST. POELTEN',
        'company': 'TRAISENPARK GMBH',
        'footer_name': 'MediaMarkt St. Poelten Traisenpark GmbH',
        'street': 'TRAISENPARK 1',
        'zip_city': '3100 ST. POELTEN',
        'ust_id': 'ATU61987654',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT41 1200 0528 4553 3502',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '295783b',
        'sitz': '3100 ST. POELTEN',
        'fil_nr': 857,
        'lg_nr': 6,
    },
    # Wels
    {
        'code': 'A115',
        'name': 'MEDIAMARKT WELS',
        'company': 'MAX CENTER GMBH',
        'footer_name': 'MediaMarkt Wels Max Center GmbH',
        'street': 'TERMINALSTRASSE 2',
        'zip_city': '4600 WELS',
        'ust_id': 'ATU65891234',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT53 1200 0528 4553 3519',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '352147b',
        'sitz': '4600 WELS',
        'fil_nr': 866,
        'lg_nr': 6,
    },
    # Villach
    {
        'code': 'A116',
        'name': 'MEDIAMARKT VILLACH',
        'company': 'ATRIO GMBH',
        'footer_name': 'MediaMarkt Villach Atrio GmbH',
        'street': 'KAERNTNER STRASSE 34',
        'zip_city': '9500 VILLACH',
        'ust_id': 'ATU66234567',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT66 1200 0528 4553 3526',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '358912b',
        'sitz': '9500 VILLACH',
        'fil_nr': 869,
        'lg_nr': 6,
    },
    # Voesendorf (SCS)
    {
        'code': 'A101',
        'name': 'MEDIAMARKT VOESENDORF',
        'company': 'SCS GMBH',
        'footer_name': 'MediaMarkt Voesendorf SCS GmbH',
        'street': 'SCS SHOPPING CENTER SUED',
        'zip_city': '2334 VOESENDORF',
        'ust_id': 'ATU61234987',
        'email': 'KUNDENSERVICE@MEDIAMARKT.AT',
        'phone': '05/700-9999',
        'fax': '',
        'bank_name': 'UNICREDIT BANK AUSTRIA AG',
        'iban': 'AT79 1200 0528 4553 3533',
        'bic': 'BKAUATWW',
        'firmenbuchnummer': '283456b',
        'sitz': '2334 VOESENDORF',
        'fil_nr': 849,
        'lg_nr': 6,
    },
]

SELLER_NAMES = [
    'CHUNG', 'MUELLER', 'HUBER', 'STEINER', 'BERGER',
    'FISCHER', 'GRUBER', 'BAUER', 'WAGNER', 'PICHLER',
    'MOSER', 'MAYER', 'HOFER', 'LEITNER', 'FUCHS',
    'EDER', 'SCHMID', 'WINKLER', 'WEBER', 'SCHWARZ',
    'MAIER', 'REITER', 'KOLLER', 'LANG', 'BRUNNER',
]

WGR_MAP = {
    'iphone': (5010, 5020), 'samsung': (5010, 5020),
    'macbook': (6000, 6010), 'ipad': (5050, 5060),
    'laptop': (6000, 6020), 'gopro': (2600, 2650),
    'tv': (1000, 1100), 'playstation': (7000, 7050),
    'xbox': (7000, 7050), 'nintendo': (7000, 7050),
    'headphones': (4000, 4030), 'dyson': (8000, 8030),
    'sony_camera': (2600, 2700), 'generic': (5000, 5500),
}

ABT_MAP = {
    'iphone': 29, 'samsung': 29, 'macbook': 27, 'ipad': 29,
    'laptop': 27, 'gopro': 21, 'tv': 24, 'playstation': 25,
    'xbox': 25, 'nintendo': 25, 'headphones': 23, 'dyson': 31,
    'sony_camera': 21, 'generic': 29,
}


def generate_rechnung_nr():
    return str(random.randint(40000000, 49999999))


def generate_kd_nr():
    return str(random.randint(900000000, 999999999))


def generate_seller():
    emp_id = random.randint(10000, 59999)
    name = random.choice(SELLER_NAMES)
    gender = random.choice(['Verkäufer', 'Verkäuferin'])
    return {'id': emp_id, 'name': name, 'label': f"{gender}: {emp_id} {name}"}


def get_wgr_nr(product_name):
    cat = detect_category(product_name)
    low, high = WGR_MAP.get(cat, WGR_MAP['generic'])
    return random.randint(low, high)


def get_abt(product_name):
    cat = detect_category(product_name)
    return ABT_MAP.get(cat, ABT_MAP['generic'])


def format_date_dot(d):
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def format_eur_rechnung(amount):
    """Format as '25,00 EUR' for Rechnung style."""
    amount = round(amount, 2)
    cents = round((amount % 1) * 100)
    integer = int(amount)
    if integer >= 1000:
        int_str = f"{integer:,}".replace(",", ".")
    else:
        int_str = str(integer)
    return f"{int_str},{cents:02d} EUR"


def format_rechnung_price(amount):
    """Format as '25,00' without EUR for table cells."""
    amount = round(amount, 2)
    cents = round((amount % 1) * 100)
    integer = int(amount)
    if integer >= 1000:
        int_str = f"{integer:,}".replace(",", ".")
    else:
        int_str = str(integer)
    return f"{int_str},{cents:02d}"


# ========================================================
# AMAZON SPECIFIC DATA
# ========================================================

AMAZON_CARD_BRANDS = [
    'Visa', 'Mastercard', 'N26 Mastercard', 'N26 Visa',
    'Erste Bank Visa', 'Raiffeisen Mastercard',
    'Bank Austria Visa', 'Sparkasse Mastercard',
    'BAWAG Visa', 'easybank Mastercard',
]


def generate_amazon_order_number():
    prefix = random.choice([301, 302, 303, 304, 305, 306, 307, 308, 309, 310, 402, 403, 404, 405])
    mid = random.randint(1000000, 9999999)
    end = random.randint(1000000, 9999999)
    return f"{prefix}-{mid}-{end}"


def generate_amazon_asin():
    chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    suffix = ''.join(random.choices(chars, k=8))
    return f"B0{suffix}"


def generate_amazon_rechnungsnummer():
    chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    suffix = ''.join(random.choices(chars, k=11))
    return f"LU{suffix}"


def generate_amazon_zahlungsreferenz():
    chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    length = random.randint(18, 22)
    return ''.join(random.choices(chars, k=length))


def generate_amazon_payment():
    brand = random.choice(AMAZON_CARD_BRANDS)
    last4 = str(random.randint(1000, 9999))
    return f"{brand} \u2022\u2022\u2022\u2022 {last4}"


def format_euro_amazon(amount):
    """Format as '15,96 €' for Amazon style."""
    amount = round(amount, 2)
    cents = round((amount % 1) * 100)
    integer = int(amount)
    if integer >= 1000:
        int_str = f"{integer:,}".replace(",", ".")
    else:
        int_str = str(integer)
    return f"{int_str},{cents:02d} \u20ac"


def format_euro_amazon_nospace(amount):
    """Format as '18,99€' for Amazon product price (no space before €)."""
    amount = round(amount, 2)
    cents = round((amount % 1) * 100)
    integer = int(amount)
    if integer >= 1000:
        int_str = f"{integer:,}".replace(",", ".")
    else:
        int_str = str(integer)
    return f"{int_str},{cents:02d}\u20ac"


def generate_amazon_filename(products, order_date, billing_name, order_number, total):
    first_product = products[0]['name'] if products else 'Artikel'
    short_product = first_product.split()[0] if first_product.split() else 'Artikel'
    if len(first_product.split()) > 1:
        product_word2 = first_product.split()[1]
    else:
        product_word2 = short_product

    day = order_date.day
    month_names_short = {
        1: 'Jan', 2: 'Feb', 3: 'Mär', 4: 'Apr', 5: 'Mai', 6: 'Jun',
        7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Okt', 11: 'Nov', 12: 'Dez'
    }
    month_short = month_names_short[order_date.month]
    year = order_date.year
    year_short = str(year)[-2:]
    date_compact = f"{day:02d}{order_date.month:02d}{year}"
    name_parts = billing_name.strip().split() if billing_name.strip() else ['Kunde']
    last_name = name_parts[-1] if name_parts else 'Kunde'
    first_name = name_parts[0] if name_parts else 'Kunde'
    total_int = int(total)

    patterns = [
        f"Amazon_Bestellung_{date_compact}",
        f"amazon_{order_number}",
        f"Rechnung_{order_number}",
        f"Amazon_{day}{month_short}{year_short}",
        f"Bestellung_{product_word2}_{day}{month_short}",
        f"{last_name}_Amazon_{day}{month_short}",
        f"amzn_{order_number[-7:]}",
        f"Amazon_Rechnung_{random.randint(1000, 9999)}",
        f"{product_word2}_{total_int}EUR_amazon",
        f"amazon_de_{date_compact}",
        f"Bestelldetails_{day}_{month_short}_{year_short}",
        f"{last_name}_{date_compact}_amazon",
        f"amazon_order_{random.randint(10000, 99999)}",
        f"AMZ_{order_number[:3]}_{day}{month_short}",
        f"{first_name}_{product_word2}_amazon",
        f"Bestellung_{day}{month_short}{year_short}",
    ]

    chosen = random.choice(patterns)
    safe = re.sub(r'[^\w\-.]', '_', chosen)
    safe = re.sub(r'_+', '_', safe).strip('_')
    return f"{safe}.pdf"


def format_date_german_no_year(d):
    """Format as '3. März' (no year)."""
    return f"{d.day}. {GERMAN_MONTHS[d.month]}"


def format_date_german_dd_month_yyyy(d):
    """Format as '02 März 2026'."""
    return f"{d.day:02d} {GERMAN_MONTHS[d.month]} {d.year}"


# ========================================================
# ROUTES
# ========================================================

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/generate-accessory', methods=['POST'])
def api_generate_accessory():
    data = request.json
    main_product = data.get('main_product', '')
    exclude = set(data.get('exclude', []))
    acc = generate_accessory(main_product, exclude)
    if acc:
        return jsonify(acc)
    return jsonify({'error': 'No accessory found'}), 404


@app.route('/api/generate', methods=['POST'])
def api_generate():
    data = request.json
    store = data.get('store', 'mediamarkt')

    receipt_type = data.get('receipt_type', 'online')

    if store == 'mediamarkt':
        if receipt_type == 'rechnung':
            return generate_mediamarkt_rechnung(data)
        return generate_mediamarkt_receipt(data)

    if store == 'amazon':
        if receipt_type == 'rechnung':
            return generate_amazon_rechnung(data)
        return generate_amazon_bestelluebersicht(data)

    if store == 'muller':
        return generate_muller_rechnung(data)

    return jsonify({'error': 'Store not yet supported'}), 400


def generate_mediamarkt_receipt(data):
    products = []

    # Product 1
    p1 = data.get('product1', {})
    if not p1.get('name'):
        return jsonify({'error': 'Product 1 name is required'}), 400
    products.append({
        'name': p1['name'].strip(),
        'article_nr': generate_artikel_nr(),
        'quantity': int(p1.get('quantity', 1)),
        'unit_price': float(p1.get('price', 0)),
        'serial': p1.get('serial', '').strip(),
    })

    used_names = {products[0]['name']}

    # Product 2
    p2 = data.get('product2', {})
    if data.get('product2_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p2.get('name', '').strip():
        products.append({
            'name': p2['name'].strip(),
            'article_nr': generate_artikel_nr(),
            'quantity': int(p2.get('quantity', 1)),
            'unit_price': float(p2.get('price', 0)),
            'serial': p2.get('serial', '').strip(),
        })
        used_names.add(p2['name'].strip())

    # Product 3
    p3 = data.get('product3', {})
    if data.get('product3_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p3.get('name', '').strip():
        products.append({
            'name': p3['name'].strip(),
            'article_nr': generate_artikel_nr(),
            'quantity': int(p3.get('quantity', 1)),
            'unit_price': float(p3.get('price', 0)),
            'serial': p3.get('serial', '').strip(),
        })

    # Compute totals
    for p in products:
        p['total'] = round(p['unit_price'] * p['quantity'], 2)

    subtotal = round(sum(p['total'] for p in products), 2)

    shipping = 0
    if should_add_shipping():
        shipping = generate_shipping_cost()

    total = round(subtotal + shipping, 2)

    # Generate fields
    order_date = get_order_date(data)
    order_number = generate_bestellnummer()
    mm_id = generate_mediamarkt_id()
    payment = generate_payment_method()

    # Addresses
    delivery_name = data.get('delivery_name', '').strip()
    delivery_street = data.get('delivery_street', '').strip()
    delivery_city = data.get('delivery_city', '').strip()

    billing_name = data.get('billing_name', '').strip()
    billing_street = data.get('billing_street', '').strip()
    billing_city = data.get('billing_city', '').strip()

    has_delivery = bool(delivery_name or delivery_street or delivery_city)

    # Render receipt HTML
    html = render_template('receipt_mediamarkt.html',
        products=products,
        order_date_str=format_date_german(order_date),
        order_number=order_number,
        mm_id=mm_id,
        payment_method=payment,
        shipping=shipping,
        subtotal=subtotal,
        total=total,
        has_delivery=has_delivery,
        delivery_name=delivery_name,
        delivery_street=delivery_street,
        delivery_city=delivery_city,
        billing_name=billing_name,
        billing_street=billing_street,
        billing_city=billing_city,
        format_euro=format_euro,
        logo_b64=MEDIAMARKT_LOGO_B64,
    )

    # Generate PDF
    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer)

    if pisa_status.err:
        return jsonify({'error': 'PDF generation failed'}), 500

    pdf_bytes = pdf_buffer.getvalue()

    # Strip metadata + inject owner data from address
    clean_pdf = strip_pdf_metadata(pdf_bytes, owner_name=billing_name, owner_location=billing_city)

    # Generate filename
    filename = generate_filename(products, order_date, billing_name, order_number, total)

    return send_file(
        io.BytesIO(clean_pdf),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf',
    )


def generate_mediamarkt_rechnung(data):
    """Generate a Barverkauf / Rechnung (in-store receipt) for MediaMarkt Austria."""
    products = []

    # Product 1
    p1 = data.get('product1', {})
    if not p1.get('name'):
        return jsonify({'error': 'Product 1 name is required'}), 400
    p1_art_nr = p1.get('article_nr', '').strip()
    products.append({
        'name': p1['name'].strip(),
        'article_nr': p1_art_nr if p1_art_nr else generate_artikel_nr(),
        'quantity': int(p1.get('quantity', 1)),
        'unit_price': float(p1.get('price', 0)),
        'serial': p1.get('serial', '').strip(),
    })

    used_names = {products[0]['name']}

    # Product 2
    p2 = data.get('product2', {})
    if data.get('product2_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p2.get('name', '').strip():
        products.append({
            'name': p2['name'].strip(),
            'article_nr': generate_artikel_nr(),
            'quantity': int(p2.get('quantity', 1)),
            'unit_price': float(p2.get('price', 0)),
            'serial': p2.get('serial', '').strip(),
        })
        used_names.add(p2['name'].strip())

    # Product 3
    p3 = data.get('product3', {})
    if data.get('product3_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p3.get('name', '').strip():
        products.append({
            'name': p3['name'].strip(),
            'article_nr': generate_artikel_nr(),
            'quantity': int(p3.get('quantity', 1)),
            'unit_price': float(p3.get('price', 0)),
            'serial': p3.get('serial', '').strip(),
        })

    # Enrich products with Rechnung-specific fields
    for i, p in enumerate(products):
        p['pos'] = i + 1
        p['total'] = round(p['unit_price'] * p['quantity'], 2)
        p['wgr_nr'] = get_wgr_nr(p['name'])
        p['abt'] = get_abt(p['name'])

    total = round(sum(p['total'] for p in products), 2)

    # Generate fields
    order_date = get_order_date(data)
    rechnung_nr = generate_rechnung_nr()
    barcode_b64 = generate_barcode_b64(rechnung_nr)
    store = random.choice(MEDIAMARKT_STORES_AT)
    seller = generate_seller()
    kd_nr = generate_kd_nr()

    # Address
    anrede = data.get('anrede', 'HERR').upper()
    billing_name = data.get('billing_name', '').strip()
    billing_street = data.get('billing_street', '').strip()
    billing_city = data.get('billing_city', '').strip()

    # Parse name into first/last for Rechnung format
    name_parts = billing_name.split()
    if len(name_parts) >= 2:
        r_last = name_parts[-1].upper()
        r_first = ' '.join(name_parts[:-1]).upper()
    elif name_parts:
        r_last = name_parts[0].upper()
        r_first = ''
    else:
        r_last = ''
        r_first = ''

    date_str = format_date_dot(order_date)

    # Render HTML
    html = render_template('receipt_mediamarkt_rechnung.html',
        products=products,
        total=total,
        date_str=date_str,
        rechnung_nr=rechnung_nr,
        barcode_b64=barcode_b64,
        store=store,
        seller=seller,
        kd_nr=kd_nr,
        anrede=anrede,
        r_last=r_last,
        r_first=r_first,
        billing_street=billing_street.upper(),
        billing_city=billing_city.upper(),
        format_eur=format_eur_rechnung,
        format_price=format_rechnung_price,
        logo_b64=MEDIAMARKT_LOGO_B64,
    )

    # Generate PDF
    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer)

    if pisa_status.err:
        return jsonify({'error': 'PDF generation failed'}), 500

    pdf_bytes = pdf_buffer.getvalue()
    clean_pdf = strip_pdf_metadata(pdf_bytes, owner_name=billing_name, owner_location=billing_city)

    # Filename
    filename = generate_filename(products, order_date, billing_name, rechnung_nr, total)

    return send_file(
        io.BytesIO(clean_pdf),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf',
    )


def _parse_amazon_products(data):
    """Parse products from form data for Amazon receipts."""
    products = []
    p1 = data.get('product1', {})
    if not p1.get('name'):
        return None, jsonify({'error': 'Product 1 name is required'}), 400
    products.append({
        'name': p1['name'].strip(),
        'quantity': int(p1.get('quantity', 1)),
        'unit_price': float(p1.get('price', 0)),
        'serial': p1.get('serial', '').strip(),
        'asin': generate_amazon_asin(),
    })
    used_names = {products[0]['name']}

    p2 = data.get('product2', {})
    if data.get('product2_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append({
                'name': acc['name'], 'quantity': acc['quantity'],
                'unit_price': acc['unit_price'], 'serial': '',
                'asin': generate_amazon_asin(),
            })
            used_names.add(acc['name'])
    elif p2.get('name', '').strip():
        products.append({
            'name': p2['name'].strip(),
            'quantity': int(p2.get('quantity', 1)),
            'unit_price': float(p2.get('price', 0)),
            'serial': p2.get('serial', '').strip(),
            'asin': generate_amazon_asin(),
        })
        used_names.add(p2['name'].strip())

    p3 = data.get('product3', {})
    if data.get('product3_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append({
                'name': acc['name'], 'quantity': acc['quantity'],
                'unit_price': acc['unit_price'], 'serial': '',
                'asin': generate_amazon_asin(),
            })
    elif p3.get('name', '').strip():
        products.append({
            'name': p3['name'].strip(),
            'quantity': int(p3.get('quantity', 1)),
            'unit_price': float(p3.get('price', 0)),
            'serial': p3.get('serial', '').strip(),
            'asin': generate_amazon_asin(),
        })

    for p in products:
        p['total'] = round(p['unit_price'] * p['quantity'], 2)
        p['unit_price_excl'] = round(p['unit_price'] / 1.20, 2)
        p['total_excl'] = round(p['unit_price_excl'] * p['quantity'], 2)
        p['unit_price_incl_calc'] = round(p['unit_price_excl'] * 1.20, 2)
        p['total_incl_calc'] = round(p['unit_price_incl_calc'] * p['quantity'], 2)

    return products, None, None


def generate_amazon_bestelluebersicht(data):
    """Generate Amazon Bestellübersicht (order summary — browser print style)."""
    products, err_resp, err_code = _parse_amazon_products(data)
    if err_resp:
        return err_resp, err_code

    # Shipping
    has_shipping = random.random() > 0.55
    if has_shipping:
        shipping_excl = random.choice([1.66, 2.49, 2.08, 3.33, 4.16])
        shipping_incl = round(shipping_excl * 1.20, 2)
    else:
        shipping_excl = 0.0
        shipping_incl = 0.0

    zwischensumme_excl = round(sum(p['total_excl'] for p in products), 2)
    gesamt_vor_ust = round(zwischensumme_excl + shipping_excl, 2)
    ust_amount = round(gesamt_vor_ust * 0.20, 2)
    total = round(gesamt_vor_ust + ust_amount, 2)

    # Dates
    order_date = get_order_date(data)
    delivery_days = random.randint(2, 5)
    delivery_date = order_date + datetime.timedelta(days=delivery_days)
    return_days = random.choice([14, 30])
    return_date = delivery_date + datetime.timedelta(days=return_days)

    # Print timestamp (browser print time)
    print_days = random.randint(0, 5)
    print_dt = delivery_date + datetime.timedelta(days=print_days)
    print_timestamp = f"{print_dt.strftime('%d.%m.%y')}, {random.randint(8,23):02d}:{random.randint(0,59):02d}"

    order_number = generate_amazon_order_number()
    payment = generate_amazon_payment()

    billing_name = data.get('billing_name', '').strip()
    billing_street = data.get('billing_street', '').strip()
    billing_city = data.get('billing_city', '').strip()

    html = render_template('receipt_amazon.html',
        products=products,
        order_date_str=format_date_german(order_date),
        order_number=order_number,
        payment=payment,
        delivery_date_str=format_date_german_no_year(delivery_date),
        return_date_str=format_date_german(return_date),
        print_timestamp=print_timestamp,
        print_url=f"https://www.amazon.de/gp/css/summary/print.html?orderID={order_number}&ref=ppx_yo2ov_dt_b_invoice",
        billing_name=billing_name,
        billing_street=billing_street,
        billing_city=billing_city,
        zwischensumme_excl=zwischensumme_excl,
        shipping_excl=shipping_excl,
        shipping_incl=shipping_incl,
        has_shipping=has_shipping,
        gesamt_vor_ust=gesamt_vor_ust,
        ust_amount=ust_amount,
        total=total,
        format_eur=format_euro_amazon,
        format_eur_ns=format_euro_amazon_nospace,
        logo_b64=AMAZON_LOGO_B64,
    )

    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer)
    if pisa_status.err:
        return jsonify({'error': 'PDF generation failed'}), 500

    pdf_bytes = pdf_buffer.getvalue()
    clean_pdf = strip_pdf_metadata(pdf_bytes, owner_name=billing_name, owner_location=billing_city)
    filename = generate_amazon_filename(products, order_date, billing_name, order_number, total)

    return send_file(
        io.BytesIO(clean_pdf),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf',
    )


def generate_amazon_rechnung(data):
    """Generate Amazon Rechnung (formal invoice)."""
    products, err_resp, err_code = _parse_amazon_products(data)
    if err_resp:
        return err_resp, err_code

    # Shipping
    has_shipping = random.random() > 0.55
    if has_shipping:
        shipping_excl = random.choice([1.66, 2.49, 2.08, 3.33, 4.16])
        shipping_incl = round(shipping_excl * 1.20, 2)
    else:
        shipping_excl = 0.0
        shipping_incl = 0.0

    zwischensumme_excl = round(sum(p['total_excl'] for p in products), 2)
    gesamt_vor_ust = round(zwischensumme_excl + shipping_excl, 2)
    ust_amount = round(gesamt_vor_ust * 0.20, 2)
    total = round(gesamt_vor_ust + ust_amount, 2)

    # Dates
    order_date = get_order_date(data)
    delivery_days = random.randint(2, 4)
    delivery_date = order_date + datetime.timedelta(days=delivery_days)

    order_number = generate_amazon_order_number()
    rechnungsnummer = generate_amazon_rechnungsnummer()
    zahlungsreferenz = generate_amazon_zahlungsreferenz()

    billing_name = data.get('billing_name', '').strip()
    billing_street = data.get('billing_street', '').strip()
    billing_city = data.get('billing_city', '').strip()

    html = render_template('receipt_amazon_rechnung.html',
        products=products,
        order_date_str=format_date_german_dd_month_yyyy(order_date),
        order_number=order_number,
        rechnungsnummer=rechnungsnummer,
        zahlungsreferenz=zahlungsreferenz,
        rechnungsdatum_str=format_date_german_dd_month_yyyy(delivery_date),
        billing_name=billing_name,
        billing_street=billing_street,
        billing_city=billing_city,
        zwischensumme_excl=zwischensumme_excl,
        shipping_excl=shipping_excl,
        shipping_incl=shipping_incl,
        has_shipping=has_shipping,
        gesamt_vor_ust=gesamt_vor_ust,
        ust_amount=ust_amount,
        total=total,
        format_eur=format_euro_amazon,
        logo_b64=AMAZON_LOGO_B64,
    )

    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer)
    if pisa_status.err:
        return jsonify({'error': 'PDF generation failed'}), 500

    pdf_bytes = pdf_buffer.getvalue()
    clean_pdf = strip_pdf_metadata(pdf_bytes, owner_name=billing_name, owner_location=billing_city)
    filename = generate_amazon_filename(products, order_date, billing_name, order_number, total)

    return send_file(
        io.BytesIO(clean_pdf),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf',
    )


def generate_muller_rechnung(data):
    products = []

    p1 = data.get('product1', {})
    if not p1.get('name'):
        return jsonify({'error': 'Product 1 name is required'}), 400
    products.append({
        'name': p1['name'].strip(),
        'article_nr': str(random.randint(1000000, 9999999)),
        'quantity': int(p1.get('quantity', 1)),
        'unit_price': float(p1.get('price', 0)),
    })

    used_names = {products[0]['name']}

    p2 = data.get('product2', {})
    if data.get('product2_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p2.get('name', '').strip():
        products.append({
            'name': p2['name'].strip(),
            'article_nr': str(random.randint(1000000, 9999999)),
            'quantity': int(p2.get('quantity', 1)),
            'unit_price': float(p2.get('price', 0)),
        })
        used_names.add(p2['name'].strip())

    p3 = data.get('product3', {})
    if data.get('product3_auto'):
        acc = generate_accessory(products[0]['name'], used_names)
        if acc:
            products.append(acc)
            used_names.add(acc['name'])
    elif p3.get('name', '').strip():
        products.append({
            'name': p3['name'].strip(),
            'article_nr': str(random.randint(1000000, 9999999)),
            'quantity': int(p3.get('quantity', 1)),
            'unit_price': float(p3.get('price', 0)),
        })

    for p in products:
        p['total'] = round(p['unit_price'] * p['quantity'], 2)

    total = round(sum(p['total'] for p in products), 2)
    netto = round(total / 1.20, 2)
    mwst = round(total - netto, 2)

    customer_full = data.get('customer_name', 'Max Mustermann')
    customer_street = data.get('customer_street', 'Musterstraße 1')
    customer_city_raw = data.get('customer_city', '1010 Wien / AT')

    parts = customer_city_raw.split('/')
    plz_city = parts[0].strip()
    country = parts[1].strip() if len(parts) > 1 else 'Österreich'
    country_map = {'AT': 'Österreich', 'DE': 'Deutschland', 'CH': 'Schweiz'}
    country = country_map.get(country, country)
    plz_parts = plz_city.split(' ', 1)
    plz = plz_parts[0]
    city = plz_parts[1] if len(plz_parts) > 1 else plz_city

    order_date = get_order_date(data)
    invoice_date = order_date + datetime.timedelta(days=random.randint(1, 3))
    shipping_date = invoice_date

    year_short = str(invoice_date.year)[2:]
    invoice_number = f"{year_short}-W-{random.randint(100000, 999999):06d}"
    order_number = f"AT{random.randint(10000000, 99999999)}H"

    payment_methods = ['PayPal', 'Klarna', 'Kreditkarte', 'eps-Überweisung']
    payment_method = random.choice(payment_methods)

    def fmt_euro_muller(amount):
        amount = round(amount, 2)
        cents = round((amount % 1) * 100)
        integer = int(amount)
        if integer >= 1000:
            int_str = f"{integer:,}".replace(",", ".")
        else:
            int_str = str(integer)
        return f"{int_str},{cents:02d} €"

    html = render_template(
        'receipt_muller.html',
        logo_b64=MULLER_LOGO_B64,
        customer_name=customer_full,
        customer_street=customer_street,
        customer_plz=plz,
        customer_city=city,
        customer_country=country,
        invoice_number=invoice_number,
        invoice_date=invoice_date.strftime('%d.%m.%y'),
        order_number=order_number,
        order_date=order_date.strftime('%d.%m.%y'),
        shipping_date=shipping_date.strftime('%d.%m.%y'),
        products=products,
        total=total,
        netto=netto,
        mwst=mwst,
        payment_method=payment_method,
        format_euro=fmt_euro_muller,
    )

    pdf_buffer = io.BytesIO()
    pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer)
    pdf_buffer.seek(0)

    pdf_bytes = pdf_buffer.getvalue()
    clean_pdf = strip_pdf_metadata(pdf_bytes, owner_name=customer_full, owner_location=f"{plz} {city}")
    filename = f"Muller_Rechnung_{invoice_date.strftime('%d%m%Y')}_{invoice_number.replace('-', '_')}.pdf"

    return send_file(
        io.BytesIO(clean_pdf),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf',
    )


@app.route('/api/scrape-product', methods=['POST'])
def api_scrape_product():
    """Extract product info from a MediaMarkt URL.

    MediaMarkt is a React SPA behind Cloudflare, so we parse the URL slug
    which contains the product name and article number.
    URL format: /de/product/_brand-product-name-details-ARTICLEID.html
    """
    data = request.json
    url = data.get('url', '').strip()

    if not url or 'mediamarkt' not in url.lower():
        return jsonify({'error': 'Invalid MediaMarkt URL'}), 400

    try:
        # Extract article number (last number before .html)
        article_nr = ''
        art_match = re.search(r'-(\d{6,8})(?:\.html)?(?:\?.*)?$', url)
        if art_match:
            article_nr = art_match.group(1)

        # Extract product name from URL slug
        # URL: .../product/_brand-model-details-ARTICLEID.html
        name = ''
        slug_match = re.search(r'/product/[_-](.+?)(?:-\d{6,8})?(?:\.html)?(?:\?.*)?$', url)
        if slug_match:
            slug = slug_match.group(1)
            # Convert slug to readable name: hyphens to spaces
            # Handle special patterns: gb, tb, mm, cm stay attached to numbers
            name = slug.replace('-', ' ').strip()
            # Capitalize properly - make it uppercase like MediaMarkt style
            name = name.upper()
            # Fix common German URL encoding artifacts
            name = name.replace('UE', 'Ü').replace('AE', 'Ä').replace('OE', 'Ö')
            name = name.replace('WUESTENSAND', 'WÜSTENSAND')
            name = name.replace('WUESTENBEIGE', 'WÜSTENBEIGE')
            name = name.replace('SCHWARZ', 'SCHWARZ')
            name = name.replace('WEISS', 'WEIß')
            # Clean trailing article number if still present
            name = re.sub(r'\s+\d{6,8}\s*$', '', name).strip()

        if not name and not article_nr:
            return jsonify({'error': 'URL konnte nicht geparst werden'}), 400

        return jsonify({
            'name': name,
            'price': 0,
            'article_nr': article_nr,
        })
    except Exception as e:
        return jsonify({'error': f'URL-Parsing fehlgeschlagen: {str(e)}'}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5051))
    app.run(debug=True, host='127.0.0.1', port=port)
