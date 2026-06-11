import re

# Email addresses
EMAIL_REGEX = re.compile(
    r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
    re.IGNORECASE
)

# Indian phone formats: e.g. +91 9876543210, 09876543210, 98765-43210, 9876543210
PHONE_REGEX = re.compile(
    r'\+?91[\-\s]?[6-9]\d{9}\b|\b0?[6-9]\d{9}\b|\b[6-9]\d{4}[\-\s]\d{5}\b'
)

# Identity Numbers: PAN (5 letters, 4 digits, 1 letter), Aadhaar (12 digits with optional separator),
# or generic account/ID sequences (9-16 contiguous digits)
PAN_REGEX = re.compile(r'\b[A-Z]{5}\d{4}[A-Z]\b', re.IGNORECASE)
AADHAAR_REGEX = re.compile(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b')
GENERIC_ID_REGEX = re.compile(r'\b\d{9,16}\b')

# URLs (especially containing tokens/query strings)
URL_REGEX = re.compile(r'https?://[^\s]+')

def scrub_pii(text: str) -> str:
    """
    Scrubs personally identifiable information (PII) from review texts.
    Redacts emails to [EMAIL], phone numbers to [PHONE], URLs to [URL], and ID numbers to [ID].
    """
    if not text:
        return ""
        
    # Redact Emails
    text = EMAIL_REGEX.sub('[EMAIL]', text)
    
    # Redact URLs
    text = URL_REGEX.sub('[URL]', text)
    
    # Redact Phone Numbers
    text = PHONE_REGEX.sub('[PHONE]', text)
    
    # Redact Identity documents & account IDs
    text = PAN_REGEX.sub('[ID]', text)
    text = AADHAAR_REGEX.sub('[ID]', text)
    text = GENERIC_ID_REGEX.sub('[ID]', text)
    
    return text
