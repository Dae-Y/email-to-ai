import sys
import subprocess
from pathlib import Path

def main():
    try:
        import streamlit
    except ImportError:
        print("Streamlit UI dependencies are not installed. Run: pip install -e .[ui]")
        sys.exit(0)
    
    app_path = Path(__file__).parent / "streamlit_app.py"
    
    cmd = [sys.executable, "-m", "streamlit", "run", str(app_path)]
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
