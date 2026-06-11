import pytest
from pulse.pipeline.scrubber import scrub_pii
from pulse.pipeline.quote_validator import validate_quote

def test_pii_scrubber():
    # Email scrubbing
    assert scrub_pii("Contact me at user@example.com") == "Contact me at [EMAIL]"
    assert scrub_pii("support@groww.in is their support mail") == "[EMAIL] is their support mail"
    
    # URL scrubbing
    assert scrub_pii("Go to http://groww.in/invest or https://google.com?q=123") == "Go to [URL] or [URL]"
    
    # Phone number scrubbing
    assert scrub_pii("My number is +91 9876543210") == "My number is [PHONE]"
    assert scrub_pii("Call 09876543210 immediately") == "Call [PHONE] immediately"
    assert scrub_pii("My alternate is 98765-43210") == "My alternate is [PHONE]"
    
    # PAN / Aadhaar / account ID scrubbing
    assert scrub_pii("PAN card: ABCDE1234F and Aadhaar: 1234 5678 9012") == "PAN card: [ID] and Aadhaar: [ID]"
    assert scrub_pii("Aadhaar with hyphens: 1234-5678-9012") == "Aadhaar with hyphens: [ID]"
    assert scrub_pii("My bank account is 1234567890123") == "My bank account is [ID]"
    
    # Verify financial values are NOT scrubbed (as per Section 7.1)
    assert scrub_pii("I lost 10k rs or 5 lakhs due to crash") == "I lost 10k rs or 5 lakhs due to crash"
    assert scrub_pii("I paid $50 for this service") == "I paid $50 for this service"

def test_quote_validator_exact_and_case():
    candidates = [
        "The app freezes exactly when the market opens, very frustrating.",
        "Customer support takes days to reply."
    ]
    
    # Exact match
    assert validate_quote("Customer support takes days to reply.", candidates)
    
    # Case-insensitive and spaces/punctuation normalized
    assert validate_quote("customer support takes days, to reply", candidates)
    assert validate_quote("the app freezes exactly when the market opens", candidates)

def test_quote_validator_ellipsis_truncation():
    candidates = [
        "The app freezes exactly when the market opens, very frustrating."
    ]
    
    # Ellipsis at the beginning
    assert validate_quote("... freezes exactly when the market opens", candidates)
    assert validate_quote("… freezes exactly when the market opens", candidates) # Unicode ellipsis
    
    # Ellipsis in the middle
    assert validate_quote("freezes exactly... very frustrating", candidates)
    assert validate_quote("the app freezes... when the market opens... frustrating", candidates)
    
    # Ellipsis at the end
    assert validate_quote("freezes exactly when the market opens...", candidates)

def test_quote_validator_failures():
    candidates = [
        "The app freezes exactly when the market opens, very frustrating."
    ]
    
    # Hallucinated extra words
    assert not validate_quote("the app freezes instantly exactly when the market opens", candidates)
    
    # Out of order segments
    assert not validate_quote("frustrating... freezes exactly", candidates)
    
    # Ellipsis with non-existent words
    assert not validate_quote("freezes exactly... extremely frustrating", candidates)
    
    # Blank/Empty quote
    assert not validate_quote("", candidates)
    assert not validate_quote("...", candidates)
