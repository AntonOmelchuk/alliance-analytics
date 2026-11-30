import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def generate_vapid_keys() -> tuple[str, str]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_bytes = private_key.private_numbers().private_value.to_bytes(32, byteorder="big")
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    vapid_private_key = base64.urlsafe_b64encode(private_bytes).decode("utf-8").rstrip("=")
    vapid_public_key = base64.urlsafe_b64encode(public_bytes).decode("utf-8").rstrip("=")
    return vapid_public_key, vapid_private_key


if __name__ == "__main__":
    public_key, private_key = generate_vapid_keys()
    print("\n=== ADD THESE KEYS TO .env ===\n")
    print(f'VAPID_PUBLIC_KEY="{public_key}"')
    print(f'VAPID_PRIVATE_KEY="{private_key}"')
    print("\n===============================\n")
