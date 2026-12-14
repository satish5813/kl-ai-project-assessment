# Sandbox for a team's PHP tests (PHPUnit) and for starting PHP projects. See app/pipeline/sandbox.py and apprun.py.
# PHP reaches a MySQL server named "localhost" through a socket file, so socat links that file to the throwaway database.
FROM php:8.3-cli
RUN apt-get update && apt-get install -y --no-install-recommends unzip socat libpq-dev libzip-dev \
    && docker-php-ext-install mysqli pdo_mysql pdo_pgsql zip \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home runner && mkdir -p /work \
    && printf 'display_errors=On\nerror_reporting=E_ALL & ~E_DEPRECATED\nmemory_limit=512M\nmysqli.default_socket=/tmp/mysqld.sock\npdo_mysql.default_socket=/tmp/mysqld.sock\n' > /usr/local/etc/php/conf.d/sandbox.ini
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer
USER 1000:1000
WORKDIR /work
