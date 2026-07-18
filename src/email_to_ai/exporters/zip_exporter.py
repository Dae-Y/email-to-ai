import zipfile
from pathlib import Path


def make_output_zip(output_dir: Path, zip_name="email-to-ai-output.zip"):
    output_dir.mkdir(parents=True, exist_ok=True)

    zip_path = output_dir / zip_name
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
        for path in output_dir.rglob("*"):
            if path.is_dir():
                continue

            if path == zip_path:
                continue

            arcname = path.relative_to(output_dir)
            zip_file.write(path, arcname)

    return zip_path
