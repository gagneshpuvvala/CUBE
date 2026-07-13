import os
from pathlib import Path

def replace_in_file(path):
    try:
        content = path.read_text(encoding="utf-8")
        if "NOVA" not in content and "Nova" not in content and "nova" not in content:
            return
            
        # Specific replacements to preserve case
        content = content.replace("NOVA", "NOVA")
        content = content.replace("Nova", "Nova")
        content = content.replace("nova", "nova")
        
        path.write_text(content, encoding="utf-8")
        print(f"Renamed inside {path}")
    except Exception as e:
        print(f"Failed on {path}: {e}")

if __name__ == "__main__":
    base = Path("c:/Users/Gagnesh/Documents/NOVA")
    
    # Process all python files
    for p in base.rglob("*.py"):
        if "venv" in p.parts or ".gemini" in p.parts or "dist" in p.parts:
            continue
        replace_in_file(p)
        
    # Process text files
    for ext in ["*.txt", "*.md", "*.env.example", "*.qss"]:
        for p in base.rglob(ext):
            if "venv" in p.parts or ".gemini" in p.parts or "dist" in p.parts:
                continue
            replace_in_file(p)
