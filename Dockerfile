# Utiliser une image Debian complète pour avoir accès à plus de paquets
FROM debian:trixie

# Configurer les sources APT pour inclure contrib et non-free
RUN echo "deb http://deb.debian.org/debian trixie main contrib non-free non-free-firmware" > /etc/apt/sources.list && \
    echo "deb http://deb.debian.org/debian-security trixie-security main contrib non-free non-free-firmware" >> /etc/apt/sources.list && \
    apt-get update -o Acquire::Retries=3 -o Acquire::http::timeout=60

# Installer Python et les dépendances système
# (unrar non-free gère les archives RAR5, contrairement à unrar-free)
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

# Définir le répertoire de travail
WORKDIR /app

# Copier les requirements et installer les dépendances Python
COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

# Copier l'application (.dockerignore exclut data/, .env et les secrets)
COPY . .

# Rendre le script d'entrypoint exécutable et créer les répertoires
RUN chmod +x docker-entrypoint.sh && mkdir -p data/covers

# Exposer le port de l'application
EXPOSE 5000

# Définir les variables d'environnement
# APP_VERSION : tag git transmis par le workflow de publication (affiché dans Configuration)
ARG APP_VERSION=dev
ENV PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION}

ENTRYPOINT ["./docker-entrypoint.sh"]
