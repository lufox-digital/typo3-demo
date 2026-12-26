# syntax=docker/dockerfile:1
FROM composer:2@sha256:e9b7acaf51666397cca0df2e570b7e1bf01a3bb8154737244025b6e215baaa0e AS composer-builder
WORKDIR /app
COPY composer.json composer.lock* patches.lock.json ./
COPY packages/ packages/
# composer-patches applies patches/ during install; without the files in the
# build context it falls back to a remote download with a null host and dies.
COPY patches/ patches/
# The credential for the private Composer sources arrives as a BuildKit secret,
# NOT as a build arg. buildx records every build arg in the SLSA provenance it
# attaches to the pushed image, and this image is public: the previous `ARG
# COMPOSER_AUTH` published a working git.netresearch.de token in the attestation
# of all 1461 published versions, readable with a single `imagetools inspect`.
# The build layers never carried it — the builder stage is not shipped — which is
# exactly why reading `docker history` said "clean" and was the wrong instrument.
#
# A secret mount is visible only inside this RUN and appears in no layer, no arg
# and no attestation. Missing secret tolerated on purpose: a build without
# credentials still resolves everything public, which is what a fork's CI and a
# local `docker compose build` get.
RUN --mount=type=secret,id=composer_auth \
    COMPOSER_AUTH="$(cat /run/secrets/composer_auth 2>/dev/null || true)" \
    composer install --no-dev --prefer-dist --no-interaction --ignore-platform-reqs --optimize-autoloader

# Throwaway: these middlewares keep the site resolver in front of eID and hide
# the fault of nr-passkeys-be 1.2.0.
RUN sed -i "s#'typo3/cms-frontend/site'#'typo3/cms-frontend/page-resolver'#" \
    vendor/netresearch/nr-llm/Configuration/RequestMiddlewares.php \
    vendor/netresearch/nr-landingpage/Configuration/RequestMiddlewares.php

# lochmueller/index reads Bootstrap Package fields with Record::get(), which
# throws for a field outside the record's type (a carousel item of type "header"
# has no bodytext); the throw drops the whole page from the search index.
# patches/lochmueller-index-bootstrap-package-optional-fields.patch reads a
# field only where the type has it. This check fails the build without it.
RUN dir=vendor/lochmueller/index/Classes/Indexing/Database/ContentType/BootstrapPackage \
    && grep -qF "\$item->has('bodytext')" "$dir/BootstrapPackageInlineContentType.php" \
    && grep -qF "\$item->has('subheader')" "$dir/BootstrapPackageInlineContentType.php" \
    && grep -qF "\$record->has('bodytext')" "$dir/BootstrapPackageSimpleContentType.php" \
    || { echo "lochmueller/index reads Bootstrap Package fields without checking" >&2; \
         echo "that the record's type has them." >&2; \
         echo "Check that patches/lochmueller-index-*.patch still applies." >&2; \
         exit 1; }

# The site package replaces bootstrap_package's Media/Rendering/Image.html with
# a copy of the 16.0.1 file that adds the decorative-image branch. The copy wins
# for every image in Text & Images, Text & Media and Images, so a change upstream
# (srcset, lazy loading, a bugfix) would never reach the site, and Renovate merges
# bootstrap_package updates on its own. This check fails the build, which is the
# required check, as soon as the installed original differs from the one the copy
# was made from. To pass it: carry the upstream change into the copy, then record
# the new file's sha256 here and the version in the copy's comment.
COPY docker/web/bootstrap-image-partial.sha256 /tmp/bootstrap-image-partial.sha256
RUN sha256sum -c /tmp/bootstrap-image-partial.sha256 \
    || { echo "bootstrap_package changed Media/Rendering/Image.html." >&2; \
         echo "Carry the change into the site package's copy of that partial," >&2; \
         echo "update the version in the copy's comment," >&2; \
         echo "and record the new checksum in docker/web/bootstrap-image-partial.sha256." >&2; \
         exit 1; }

# Same guard for the copies of the Text, Textpic* and Textmedia* templates the
# site package carries so the Visual Editor can edit their bodytext
# (f:render.text instead of f:format.html).
COPY docker/web/bootstrap-text-templates.sha256 /tmp/bootstrap-text-templates.sha256
RUN sha256sum -c /tmp/bootstrap-text-templates.sha256 \
    || { echo "bootstrap_package changed a Text, Textpic or Textmedia template." >&2; \
         echo "Carry the change into the site package's copy of that template," >&2; \
         echo "update the version in the copy's comment," >&2; \
         echo "and record the new checksum in docker/web/bootstrap-text-templates.sha256." >&2; \
         exit 1; }

FROM php:8.6-fpm-alpine@sha256:c4b07d9447585a52c9a8436ef86b416be68c9ba69cc6cfc174ad5a274be76499 AS runtime
# Both imagick and GD are built with WebP and AVIF: TYPO3 picks its processor
# from the install-wide setting, and core's imageFileConversionFormats can only
# deliver a modern format if the one in use can encode it. AVIF reaches
# ImageMagick through the HEIF coder, hence imagemagick-heic. Without a working
# AVIF delegate ImageMagick writes empty .avif files instead of failing.
#
# Ghostscript is ImageMagick's PDF and PostScript delegate. Without it the
# Install Tool's "Read pdf" and "Read ai" tests fail and FAL renders no preview
# for an uploaded PDF, although GFX/imagefile_ext lists both formats.
#
# core's image conversion needs these encoders: the WebP delivery the build
# asserts comes from core.
#
# On PHP 8.6 the stable phpredis 6.3.0 and imagick 3.8.1 do not compile.
# phpredis 6.4.0RC3 and imagick commit 6e058f2 on master do. Return to
# stable releases once phpredis 6.4.0 and an imagick release support 8.6.
# The 8.6 base image does not compile mbstring in, so it is built here.
RUN --mount=type=bind,from=ghcr.io/php/pie:1.6.4-bin@sha256:884a8acc7c2ead5091d93aa584d2af7f339ece214071c0abc80e0dae29093747,source=/pie,target=/usr/local/bin/pie \
    apk add --no-cache --virtual .build-deps \
        freetype-dev libjpeg-turbo-dev libpng-dev libzip-dev icu-dev oniguruma-dev linux-headers \
        libwebp-dev libavif-dev imagemagick-dev $PHPIZE_DEPS \
    && apk add --no-cache \
        'nginx>=1.30.7-r0' mariadb-client openssl freetype libjpeg-turbo libpng libzip icu-libs oniguruma \
        imagemagick imagemagick-webp imagemagick-heic libwebp libavif \
        ffmpeg poppler-utils chromium font-liberation nodejs ghostscript \
    && docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp --with-avif \
    && docker-php-ext-install -j$(nproc) gd intl mbstring mysqli pcntl pdo_mysql zip exif \
    && pie install --no-interaction 'phpredis/phpredis:^6.4@RC' \
        'imagick/imagick:dev-master#6e058f221ce6e51173608b99da6e47e45b621934' \
    && docker-php-ext-enable redis imagick \
    && apk del .build-deps
# opcache.validate_timestamps stays at PHP's default (on, every 2 s). php-fpm
# keeps running while `make update` rewrites PHP files it includes from the
# CLI: cache:flush and cache:warmup regenerate var/cache/code, extension:setup
# may rewrite config/system/settings.php. The CLI cannot reset php-fpm's
# opcache, so without the timestamp check those changes would stay invisible
# until the next container restart.
RUN { \
    echo 'opcache.memory_consumption=256'; \
    echo 'opcache.interned_strings_buffer=16'; \
    echo 'opcache.max_accelerated_files=20000'; \
    echo 'opcache.jit=off'; \
    echo 'upload_max_filesize=50M'; \
    echo 'post_max_size=50M'; \
    echo 'memory_limit=512M'; \
    echo 'max_execution_time=240'; \
    echo 'max_input_vars=1500'; \
    echo 'error_reporting=E_ALL & ~E_DEPRECATED'; \
    echo 'display_errors=Off'; \
    echo 'expose_php=Off'; \
    echo 'session.cookie_httponly=1'; \
    echo 'session.cookie_secure=1'; \
    echo 'session.cookie_samesite=Lax'; \
    echo 'session.use_strict_mode=1'; \
    echo 'session.upload_progress.enabled=0'; \
} > /usr/local/etc/php/conf.d/typo3.ini
# composer.lock is resolved for config.platform.php, and the builder stage
# installs with --ignore-platform-reqs, so Composer does not notice when the
# base image moves to another PHP minor version. This stops the build instead.
RUN --mount=type=bind,from=composer-builder,source=/app/composer.json,target=/tmp/composer.json \
    php -r '$pin = json_decode(file_get_contents("/tmp/composer.json"), true)["config"]["platform"]["php"] ?? ""; \
        $want = implode(".", array_slice(explode(".", $pin), 0, 2)); \
        $have = PHP_MAJOR_VERSION . "." . PHP_MINOR_VERSION; \
        if ($want !== $have) { \
            fwrite(STDERR, "The base image has PHP $have, composer.json pins config.platform.php to \"$pin\".\n" \
                . "Change the pin and run composer update, or keep the base image on PHP $want.\n"); \
            exit(1); \
        }'
WORKDIR /var/www
# COPY ordered: rarely-changed infra first, frequently-changed app code last
COPY docker/web/nginx.conf /etc/nginx/nginx.conf
COPY docker/web/security-headers.conf /etc/nginx/security-headers.conf
COPY docker/web/security.txt docker/web/speculation-rules.json /etc/nginx/static/
# The folder belongs to Caddy, which reads it from its ./docker/caddy mount.
COPY docker/caddy/error-pages/ /etc/nginx/error-pages/
COPY docker/web/php-fpm.conf /usr/local/etc/php-fpm.d/zz-typo3.conf
COPY docker/web/entrypoint.sh /entrypoint.sh
COPY data/fileadmin/ /seed/fileadmin/
# _temp_ and _recycler_ hold what TYPO3 writes on the fly (import/export dumps,
# deleted files). In the seed they would be copied into every instance on every
# boot, which is how two .t3d dumps of the demo's records became public. Only
# the placeholder files TYPO3 creates there itself may be committed.
RUN stray=$(find /seed/fileadmin \( -path '*/_temp_/*' -o -path '*/_recycler_/*' \) \
        -type f ! -name index.html ! -name .htaccess) \
    && if [ -n "$stray" ]; then \
        printf 'data/fileadmin/ carries files in a _temp_ or _recycler_ folder:\n%s\n' "$stray" >&2; \
        exit 1; \
    fi
COPY data/seed-*.sql data/
# The seeded EXT:form definitions, outside /seed/fileadmin on purpose: the
# fileadmin sync in entrypoint.sh copies back every seed file the volume lacks,
# and these are deleted from fileadmin once they are moved into the database.
COPY data/forms/ data/forms/
COPY --from=composer-builder /app/vendor/ vendor/
COPY --from=composer-builder /app/public/ public/
COPY config/ config/
COPY packages/ packages/
# The Open Graph card is served from a fixed docroot path rather than from the
# extension's published /_assets/<hash>/ directory, because a meta tag needs an
# absolute URL that can be written down. fileadmin is not an option either:
# entrypoint.sh adds a file there only where the volume lacks it, so a changed
# card would never replace the one an instance already has.
# The source of truth stays in the site package next to its HTML source.
COPY packages/netresearch-demo-site/Resources/Public/Images/og-card.png public/og-card.png
# Second half of this instruction: nr-repurpose's HTML -> PNG renderer is a Node
# script with one dependency of its own, shipped with the extension as
# package.json/package-lock.json. Without this install every schaubild and
# story slide fails with "Cannot find module 'playwright-core'" while the job
# still reports progress 100.
#
# npm is build-time only and removed again: it is not needed at runtime and the
# renderer never installs anything itself.
#
# --ignore-scripts: no lifecycle script runs during the install. playwright-core
# does not need one (browser downloads belong to the `playwright` package, which
# this is not), so nothing is lost and an install-time script cannot execute.
#
# The `require` at the end is a gate, not decoration. A silent no-op install
# would otherwise ship exactly the state this fixes, and the failure would only
# reappear on the instance.
RUN chmod +x /entrypoint.sh \
    && mkdir -p public/fileadmin public/typo3temp/assets/_processed_ var/log var/cache var/lock var/charset var/labels \
    && chown -R www-data:www-data public/fileadmin public/typo3temp var \
    && apk add --no-cache --virtual .node-deps npm \
    && cd vendor/netresearch/nr-repurpose/Resources/Private/NodeRenderer \
    && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci --omit=dev --ignore-scripts --no-audit --no-fund \
    && node -e "require('playwright-core'); console.log('playwright-core resolves')" \
    && cd /var/www \
    && apk del .node-deps

# nr-repurpose renders HTML -> PNG via the system chromium (no Playwright download)
ENV CHROMIUM_PATH=/usr/bin/chromium-browser \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --start-period=300s --retries=3 \
    CMD wget -q -O /dev/null --header="Host: ${TYPO3_DOMAIN:-localhost}" http://127.0.0.1/ || exit 1
# Root on purpose: entrypoint.sh chowns var, fileadmin, typo3temp and
# config/system (all but typo3temp are named volumes in compose.yml) to
# www-data before it execs the CMD. The php-fpm
# pool workers run as www-data (the base image's www.conf) and the nginx
# workers as nginx (the Alpine package's compiled-in --user).
# nosemgrep: dockerfile.security.missing-user-entrypoint.missing-user-entrypoint
ENTRYPOINT ["/entrypoint.sh"]
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["sh", "-c", "php-fpm -D && nginx -g 'daemon off;'"]

FROM runtime AS dev
RUN { \
    echo 'opcache.validate_timestamps=1'; \
    echo 'opcache.revalidate_freq=0'; \
    echo 'display_errors=On'; \
    echo 'error_reporting=E_ALL'; \
} > /usr/local/etc/php/conf.d/zz-dev.ini
# Keep TYPO3's exception page in the browser instead of the static error page.
RUN sed -i 's/fastcgi_intercept_errors on;/fastcgi_intercept_errors off;/' /etc/nginx/nginx.conf \
    && grep -q 'fastcgi_intercept_errors off;' /etc/nginx/nginx.conf
