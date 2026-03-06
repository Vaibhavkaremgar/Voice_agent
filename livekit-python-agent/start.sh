#!/bin/bash

# Start Ollama server in background
ollama serve &

# Wait for Ollama to be ready
sleep 5

# Start your Python application
python3 your_main_app.py
