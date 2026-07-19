import os
from pathlib import Path
from email_to_ai.pipeline import SUPPORTED_EXTENSIONS

def is_supported_file(filename: str) -> bool:
    """Check if the filename suffix is supported (.msg or .eml)."""
    return Path(filename).suffix.lower() in SUPPORTED_EXTENSIONS

def is_supported_email_file(filename: str) -> bool:
    """Check if the filename suffix is supported (.msg or .eml) case-insensitively."""
    if not filename:
        return False
    return Path(filename).suffix.lower() in SUPPORTED_EXTENSIONS

def sanitize_relative_path(filename: str) -> Path:
    """
    Sanitize filename/relative path to prevent path traversal.
    Returns a clean relative Path.
    """
    # Replace backslashes with forward slashes for cross-platform safety
    path_str = filename.replace("\\", "/")
    path_obj = Path(path_str)
    
    parts = []
    for part in path_obj.parts:
        if part in ("..", ".", "") or not part.strip():
            continue
        # Strip potentially dangerous prefix/suffix on Windows (e.g. volume letters like C:)
        part = part.replace(":", "")
        parts.append(part)
        
    if not parts:
        raise ValueError("Invalid or unsafe file path")
        
    return Path(*parts)

def filter_and_save_files(uploaded_files: list, target_dir: Path) -> dict:
    """
    Filters uploaded files for supported extensions, prevents path traversal,
    saves them to target_dir preserving relative directories, and returns stats.
    """
    saved_count = 0
    ignored_count = 0
    
    for uploaded_file in uploaded_files:
        name = uploaded_file.name
        if not is_supported_file(name):
            ignored_count += 1
            continue
            
        try:
            safe_rel_path = sanitize_relative_path(name)
            dest_path = target_dir / safe_rel_path
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(uploaded_file.read())
            saved_count += 1
        except Exception:
            ignored_count += 1
            
    return {
        "saved_count": saved_count,
        "ignored_count": ignored_count
    }

def read_conversion_outputs(output_dir: Path, zip_path: Path) -> dict:
    """Reads the generated ZIP bytes and AI upload guide text into memory."""
    zip_bytes = b""
    if zip_path.exists():
        zip_bytes = zip_path.read_bytes()
        
    guide_text = ""
    guide_path = output_dir / "AI_UPLOAD_GUIDE.md"
    if guide_path.exists():
        guide_text = guide_path.read_text(encoding="utf-8")
        
    return {
        "zip_bytes": zip_bytes,
        "guide_text": guide_text
    }

def get_file_extension_counts(uploaded_files: list) -> dict:
    """Returns counts of normalized lowercase extensions in uploaded files."""
    counts = {}
    for f in uploaded_files:
        ext = Path(f.name).suffix.lower()
        counts[ext] = counts.get(ext, 0) + 1
    return counts

def format_bytes(size: int) -> str:
    """Format bytes into human-readable string (e.g., B, KB, MB, GB)."""
    if size < 0:
        return "0 Bytes"
    for unit in ['Bytes', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            if unit == 'Bytes':
                return f"{int(size)} Bytes"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"

def build_preflight_scan(uploaded_files: list) -> dict:
    """
    Analyzes uploaded files and returns preflight statistics.
    Each file object in uploaded_files should have `.name` and `.size` attributes.
    """
    total_files = len(uploaded_files)
    supported_files = []
    ignored_files = []
    
    msg_count = 0
    eml_count = 0
    
    for f in uploaded_files:
        name = f.name
        if is_supported_email_file(name):
            supported_files.append(f)
            ext = Path(name).suffix.lower()
            if ext == '.msg':
                msg_count += 1
            elif ext == '.eml':
                eml_count += 1
        else:
            ignored_files.append(name)
            
    supported_count = len(supported_files)
    unsupported_count = len(ignored_files)
    
    total_supported_size = sum(f.size for f in supported_files)
    largest_supported_size = max((f.size for f in supported_files), default=0)
    
    return {
        "total_files": total_files,
        "supported_count": supported_count,
        "unsupported_count": unsupported_count,
        "msg_count": msg_count,
        "eml_count": eml_count,
        "total_supported_size": total_supported_size,
        "largest_supported_size": largest_supported_size,
        "ignored_files": ignored_files
    }

def list_ignored_files(uploaded_files: list, max_items=10) -> list:
    """Returns list of ignored filenames up to max_items."""
    ignored = []
    for f in uploaded_files:
        if not is_supported_email_file(f.name):
            ignored.append(f.name)
            if len(ignored) >= max_items:
                break
    return ignored

def read_output_summary(output_dir: Path) -> dict:
    """
    Inspects output_dir to count actual generated files (like AI chunks and boilerplate assets).
    """
    output_dir = Path(output_dir)
    
    ai_chunks_dir = output_dir / "ai_chunks"
    ai_chunks_count = 0
    if ai_chunks_dir.is_dir():
        ai_chunks_count = len([f for f in ai_chunks_dir.iterdir() if f.is_file()])
        
    boilerplate_dir = output_dir / "boilerplate_assets"
    boilerplate_count = 0
    if boilerplate_dir.is_dir():
        boilerplate_count = len([f for f in boilerplate_dir.iterdir() if f.is_file()])
        
    return {
        "ai_chunks_count": ai_chunks_count,
        "boilerplate_count": boilerplate_count
    }
