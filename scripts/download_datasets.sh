#!/usr/bin/env sh

set -eu

cd "$(dirname "$0")/.."

mkdir -p data/raw docs/licenses

download() {
    echo "Downloading: $1"

    curl \
        --fail \
        --location \
        --retry 2 \
        --connect-timeout 20 \
        --max-time 900 \
        "$1" \
        -o "$2.tmp"

    mv "$2.tmp" "$2"
}

echo "Downloading CWE catalog"

download \
    "https://cwe.mitre.org/data/xml/cwec_latest.xml.zip" \
    "data/raw/cwe.xml.zip"

echo "Saving source licenses"

download \
    "https://cwe.mitre.org/about/termsofuse.html" \
    "docs/licenses/CWE.html"

download \
    "https://www.nist.gov/open/license" \
    "docs/licenses/NIST.html"

NVD_BASE="https://nvd.nist.gov/feeds/json/cve/2.0"

for year in 2025 2026; do
    name="nvdcve-2.0-${year}"

    meta="data/raw/${name}.meta"
    archive="data/raw/${name}.json.gz"

    download \
        "${NVD_BASE}/${name}.meta" \
        "${meta}.new"

    if [ -f "$archive" ] &&
       [ -f "$meta" ] &&
       cmp -s "${meta}.new" "$meta"; then

        echo "NVD ${year}: archive already up to date"
        rm "${meta}.new"

    else
        download \
            "${NVD_BASE}/${name}.json.gz" \
            "$archive"

        mv "${meta}.new" "$meta"
    fi
done

echo "Download completed"