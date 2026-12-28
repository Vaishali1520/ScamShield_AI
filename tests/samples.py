"""Harmless sample data used by the tests and by check_models.py.
Scam-style samples are generic made-up texts; domains use reserved example names or TEST-NET addresses."""

MESSAGES = [
    ("normal English",
     "Hi Rahul, the team meeting is moved to 4 PM tomorrow. See you in the conference room."),
    ("suspicious English",
     "URGENT: Your bank account will be blocked today. Click the link and share your OTP to complete KYC."),
    ("normal Hindi",
     "कल शाम 5 बजे हम चाय पर मिलते हैं। मैं मिठाई लेकर आऊँगा।"),
    ("suspicious Hindi",
     "आपका बैंक खाता आज बंद हो जाएगा। तुरंत इस लिंक पर क्लिक करें और अपना ओटीपी भेजें।"),
    ("normal mixed Hindi-English",
     "Your order आज शाम तक deliver हो जाएगा, thank you for shopping with us."),
    ("suspicious mixed Hindi-English",
     "Congratulations! आपने 50,000 रुपये की lottery जीती है। Claim करने के लिए तुरंत click करें और अपनी bank details भेजें।"),
]

URLS = [
    ("normal URL", "https://www.wikipedia.org/"),
    ("normal URL", "https://www.python.org/downloads/"),
    ("suspicious-looking URL", "http://secure-login-verify-account.example-bank-update.xyz/signin"),
    ("suspicious-looking URL", "http://192.0.2.10/bank/login/verify.php"),
]

INVALID_URLS = ["", "not a url", "ftp://example.com/file", "http://nodot", "javascript:alert(1)"]
