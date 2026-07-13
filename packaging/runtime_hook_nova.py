# PyInstaller runtime hook: SSL certs for frozen NOVA (httpx / HTTPS).
import os

try:
    import certifi

    ca = certifi.where()
    os.environ.setdefault("SSL_CERT_FILE", ca)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)
except ImportError:
    pass
