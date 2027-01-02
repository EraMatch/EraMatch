import os
import secrets

# config requires it
os.environ.setdefault("WEBHOOK_SECRET", secrets.token_hex(32))
