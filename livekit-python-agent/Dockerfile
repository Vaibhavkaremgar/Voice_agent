# Use official Ollama base image
FROM ollama/ollama:latest

# Install Python
RUN apt-get update && apt-get install -y python3 python3-pip

# Set working directory
WORKDIR /app

# Copy requirements
COPY requirements.txt .
RUN pip3 install -r requirements.txt

# Copy application code
COPY . .

# Pre-download Ollama models during build
RUN ollama serve & sleep 5 && \
    ollama pull qwen2.5:1.5b && \
    ollama pull tinyllama && \
    ollama pull qwen2.5:0.5b && \
    pkill ollama

# Expose ports
EXPOSE 8000 11434

# Start script that runs both Ollama and your app
COPY start.sh .
RUN chmod +x start.sh

CMD ["./start.sh"]
