"""
Environment Variable Loader
Loads .env file and validates required keys
"""
import os
from pathlib import Path

def load_env():
    """Load environment variables from .env file"""
    env_path = Path(__file__).parent / '.env'
    
    if not env_path.exists():
        print("WARNING: .env file not found!")
        print("Copy .env.example to .env and fill in your API keys")
        return False
    
    # Simple .env parser
    with open(env_path, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ[key.strip()] = value.strip()
    
    return True

def validate_env():
    """Validate required environment variables"""
    required = [
        'GROQ_API_KEY',
        'SARVAM_API_KEY',
        'LIVEKIT_API_KEY',
        'LIVEKIT_API_SECRET',
    ]
    
    missing = []
    for key in required:
        if not os.getenv(key):
            missing.append(key)
    
    if missing:
        print("ERROR: Missing required environment variables:")
        for key in missing:
            print(f"  - {key}")
        return False
    
    print("✅ All required environment variables are set")
    return True

if __name__ == "__main__":
    if load_env():
        validate_env()
