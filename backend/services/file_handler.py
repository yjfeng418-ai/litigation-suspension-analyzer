import hashlib
import os
import shutil
import tempfile
import zipfile

from config import UPLOAD_DIR

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".txt", ".md", ".markdown"}
ZIP_EXTENSIONS = {".zip"}


def get_file_hash(file_path: str) -> str:
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def detect_file_type(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext in SUPPORTED_EXTENSIONS:
        return ext.lstrip(".")
    if ext in ZIP_EXTENSIONS:
        return "zip"
    return "unknown"


def is_supported(filename: str) -> bool:
    ext = os.path.splitext(filename)[1].lower()
    return ext in SUPPORTED_EXTENSIONS


def is_zip(filename: str) -> bool:
    ext = os.path.splitext(filename)[1].lower()
    return ext in ZIP_EXTENSIONS


def save_upload(file_content: bytes, filename: str) -> str:
    raw = filename or "uploaded_file"
    normalized = raw.replace("\\", "/")
    # Reject path traversal
    if ".." in normalized.split("/"):
        raise ValueError(f"Unsafe filename: {raw}")
    safe_name = os.path.basename(normalized)
    if not safe_name or safe_name == "/":
        safe_name = "uploaded_file"

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    file_path = os.path.join(UPLOAD_DIR, safe_name)

    counter = 1
    base, ext = os.path.splitext(safe_name)
    while os.path.exists(file_path):
        file_path = os.path.join(UPLOAD_DIR, f"{base}_{counter}{ext}")
        counter += 1

    with open(file_path, "wb") as f:
        f.write(file_content)

    return file_path


def extract_zip(zip_path: str) -> list[str]:
    """Extract ZIP and return list of extracted file paths (supported formats only)."""
    extracted = []
    extract_dir = os.path.join(UPLOAD_DIR, "zip_extracted")
    os.makedirs(extract_dir, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            if member.endswith("/"):
                continue
            filename = os.path.basename(member)
            if not is_supported(filename):
                continue
            dest = os.path.join(extract_dir, filename)
            counter = 1
            base, ext = os.path.splitext(filename)
            while os.path.exists(dest):
                dest = os.path.join(extract_dir, f"{base}_{counter}{ext}")
                counter += 1
            with zf.open(member) as src:
                with open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            extracted.append(dest)

    return extracted
