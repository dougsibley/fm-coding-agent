import json
import ssl
import urllib.error
import urllib.request

GEO_URL = "https://ipapi.co/json/"

translations = {
    'en': 'Hello World',
    'es': 'Hola Mundo',
    'fr': 'Bonjour le monde',
    'de': 'Hallo Welt',
    'it': 'Ciao Mondo',
    'ja': 'こんにちは、世界',
    'ko': '안녕하세요, 세상',
    'zh': '你好，世界',
    'ru': 'Привет, мир',
    'ar': 'مرحبا بالعالم',
    'pt': 'Olá Mundo',
    'hi': 'नमस्ते, दुनिया',
    'nl': 'Hallo Wereld',
    'sv': 'Hej världen',
    'pl': 'Witaj świecie',
    'tr': 'Merhaba Dünya',
    'el': 'Γεια σου Κόσμε',
    'he': 'שלום עולם',
    'bn': 'ওহে বিশ্ব',
    'vi': 'Xin chào thế giới',
    'th': 'สวัสดีชาวโลก',
    'id': 'Halo Dunia',
    'uk': 'Привіт, світе',
    'cs': 'Ahoj světe',
    'fi': 'Hei maailma',
    'da': 'Hej verden',
    'no': 'Hei verden',
    'nb': 'Hei verden',
    'hu': 'Helló Világ',
    'ro': 'Salut lume',
    'fa': 'سلام دنیا',
    'ur': 'ہیلو دنیا',
    'sw': 'Habari Dunia',
    'ms': 'Helo Dunia',
}


def _ssl_context():
    """Use certifi's CA bundle if installed (fixes missing certs on some macOS Pythons)."""
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def get_location():
    """Look up the user's location from their public IP address."""
    request = urllib.request.Request(GEO_URL, headers={'User-Agent': 'helloworld-geo/1.0'})
    with urllib.request.urlopen(request, timeout=10, context=_ssl_context()) as response:
        data = json.load(response)
    if data.get('error'):
        raise RuntimeError(data.get('reason', 'Geolocation lookup failed'))
    return data


def top_languages(location, count=3):
    """Return up to `count` language codes (ordered by prominence) for the
    country in `location`, keeping only ones we have a translation for."""
    codes = []
    for tag in location.get('languages', '').split(','):
        code = tag.strip().split('-')[0].lower()
        if code in translations and code not in codes:
            codes.append(code)
    return codes[:count]


def main():
    try:
        location = get_location()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError) as e:
        print(f"Could not determine your location: {e}")
        print(translations['en'])
        return

    country = location.get('country_name', 'unknown country')
    print(f"Detected location: {location.get('city', '?')}, {country} (IP {location.get('ip', '?')})")

    codes = top_languages(location)
    if not codes:
        print("No supported languages found for your country; defaulting to English.")
        codes = ['en']

    print(f"Top languages in {country}:")
    for code in codes:
        print(f"{code} - {translations[code]}")


if __name__ == "__main__":
    main()
