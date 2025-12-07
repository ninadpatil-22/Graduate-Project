import os
import random
import string

DECOY_DIR = r"C:\Decoys"

def fake_encrypt_file(path: str):
    # Overwrite file with fake encrypted bytes
    fake_key = "".join(random.choices(string.ascii_letters + string.digits, k=32))
    payload = f"*** FAKE ENCRYPTED BY RANSOMWARE SIM ***\nKEY={fake_key}\n".encode("utf-8")
    with open(path, "wb") as f:
        f.write(payload)

def main():
    if not os.path.isdir(DECOY_DIR):
        print(f"Decoy dir not found: {DECOY_DIR}")
        return

    files = []
    for name in os.listdir(DECOY_DIR):
        full = os.path.join(DECOY_DIR, name)
        if (
            os.path.isfile(full)
            and not name.endswith(".encrypted")
            and name != "README_RESTORE_FILES.txt"
        ):
            files.append(full)

    if not files:
        print("No decoy files found to encrypt.")
        return

    # 1) Encrypt + rename each file
    for full in files:
        print(f"Encrypting {full}")
        fake_encrypt_file(full)
        enc_name = full + ".encrypted"
        os.rename(full, enc_name)

    # 2) Drop ransom note
    note_path = os.path.join(DECOY_DIR, "README_RESTORE_FILES.txt")
    with open(note_path, "w", encoding="utf-8") as f:
        f.write(
            "All your important files have been encrypted.\n"
            "To recover them, send 5 BTC to the specified wallet.\n"
            "This is a SIMULATED ransomware note for BlueCanary demo.\n"
        )

    print("Ransomware simulation complete.")

if __name__ == "__main__":
    main()
