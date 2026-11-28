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
    'hi': 'नमस्ते, दुनिया'
}

lang = input("Enter language code (e.g., 'en' for English): ").strip().lower()
if lang in translations:
    print(translations[lang])
else:
    print("Language not supported.")