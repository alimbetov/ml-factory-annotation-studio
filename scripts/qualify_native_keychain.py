"""Explicit native keychain qualification with random synthetic credential, cleanup required."""
import secrets
import sys
import uuid
from desktop.native_refresh_store import NativeRefreshStore

def main():
    store=NativeRefreshStore()
    args=("https://qualification.example.invalid","desktop-test",str(uuid.uuid4()))
    value=secrets.token_urlsafe(32)
    try:
        assert store.load(*args) is None
        store.save(*args,value)
        assert store.load(*args)==value
        rotated=secrets.token_urlsafe(32)
        store.save(*args,rotated)
        assert store.load(*args)==rotated
    finally:
        store.delete(*args)
    assert store.load(*args) is None
    print("Native credential roundtrip PASS; synthetic credential deleted:",sys.platform)

if __name__=="__main__":main()
