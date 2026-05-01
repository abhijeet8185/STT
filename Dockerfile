# Use an official Python runtime as a parent image
FROM python:3.10-slim

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Install system dependencies
# ffmpeg is required for Demucs and audio processing
# build-essential is often needed for compiling some python wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory in the container
WORKDIR /app

# Copy the requirements file into the container
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application code
COPY . .

# Make scripts executable
RUN chmod +x run_sarvam.sh run_all_sarvam.sh run_cleanup.sh

# Default command matches the original workflow
# However, for a persistent pod/VM instance, you might want it to stay alive 
# or just run the batch script and exit.
ENTRYPOINT ["./run_all_sarvam.sh"]
