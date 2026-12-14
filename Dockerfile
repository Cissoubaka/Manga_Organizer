# Use a full Debian image to get access to more packages
FROM debian:trixie

# Configure the APT sources to include contrib and non-free
RUN echo "deb http://deb.debian.org/debian trixie main contrib non-free non-free-firmware" > /etc/apt/sources.list && \
    echo "deb http://deb.debian.org/debian-security trixie-security main contrib non-free non-free-firmware" >> /etc/apt/sources.list && \
    apt-get update -o Acquire::Retries=3 -o Acquire::http::timeout=60

# Install Python and the system dependencies
# (non-free unrar handles RAR5 archives, unlike unrar-free)
RUN apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-lxml \
    p7zip-full \
    libxml2 \
    libxslt1.1 \
    unrar \
    ca-certificates \
    curl \
    amule-utils \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory
WORKDIR /app

# Copy the requirements and install the Python dependencies
COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

# Copy the application (.dockerignore excludes data/, .env and the secrets)
COPY . .

# Make the entrypoint script executable and create the directories
RUN chmod +x docker-entrypoint.sh && mkdir -p data/covers

# Expose the application port
EXPOSE 5000

# Set the environment variables
# APP_VERSION: git tag passed by the publishing workflow (shown in Settings)
ARG APP_VERSION=dev
ENV PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION}

ENTRYPOINT ["./docker-entrypoint.sh"]
