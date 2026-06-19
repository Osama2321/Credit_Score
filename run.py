import sys
import os
import uvicorn
from dotenv import load_dotenv

# Automatically look for and parse credentials within the local workspace environment configuration file
load_dotenv()

if __name__ == "__main__":
    # Point uvicorn straight to your modularized application file structure layer
    config = uvicorn.Config(
        "main:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
        reload=True # Enable hot-reloading for fast UI/code changes in VS Code
    )
    server = uvicorn.Server(config)

    print("\n" + "="*80)
    print("Starting production multi-agent ecosystem portal linked to LIVE Band network...")
    print("Point your browser UI framework to http://127.0.0.1:8000")
    print("="*80 + "\n")

    server.run()