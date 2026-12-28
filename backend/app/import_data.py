import argparse
import gzip
import hashlib
import re

from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring

from sqlalchemy import delete, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database import SessionLocal

from app.models import (
    DataSource,
    ImportRun,
    CweWeakness,
    CweRelation,
    CveRecord,
    CveWeakness,
)


CWE_SOURCE = {
    "code": "cwe",
    "publisher": "The MITRE Corporation",
    "url": (
        "https://cwe.mitre.org/data/xml/"
        "cwec_latest.xml.zip"
    ),
    "license_url": (
        "https://cwe.mitre.org/about/termsofuse.html"
    ),
}

NVD_BASE = "https://nvd.nist.gov/feeds/json/cve/2.0"

REQUIRED_CWE = {
    20, 79, 89, 352, 862, 916,
}


def as_utc(value):
    result = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if result.tzinfo is None:
        result = result.replace(
            tzinfo=timezone.utc
        )

    return result.astimezone(timezone.utc)


def read_cwe(path):
    with ZipFile(path) as archive:
        entries = [
            item
            for item in archive.infolist()
            if item.filename.lower().endswith(".xml")
        ]

        if (
            len(entries) != 1
            or entries[0].file_size > 128 * 1024 * 1024
        ):
            raise ValueError(
                "Неожиданная структура архива CWE"
            )

        raw = archive.read(entries[0])

    root = fromstring(raw)

    if root.tag.split("}")[-1] != "Weakness_Catalog":
        raise ValueError("Неизвестный формат CWE")

    nodes = root.findall(
        "./{*}Weaknesses/{*}Weakness"
    )

    weaknesses = [
        {
            "id": int(node.attrib["ID"]),
            "name": node.attrib["Name"],
            "abstraction": node.attrib["Abstraction"],
            "status": node.attrib["Status"],
        }
        for node in nodes
    ]

    ids = {
        row["id"]
        for row in weaknesses
    }

    if (
        not REQUIRED_CWE <= ids
        or len(ids) != len(weaknesses)
    ):
        raise ValueError(
            "Каталог CWE неполон или содержит дубликаты"
        )

    edges = set()
    skipped = 0

    for node in nodes:
        source = int(node.attrib["ID"])

        for relation in node.findall(
            "./{*}Related_Weaknesses/{*}Related_Weakness"
        ):
            target = int(relation.attrib["CWE_ID"])

            if target not in ids or source == target:
                skipped += 1
                continue

            edges.add(
                (
                    source,
                    target,
                    relation.attrib["Nature"],
                    int(relation.attrib["View_ID"]),
                )
            )

    if not edges:
        raise ValueError("Связи CWE не найдены")

    relations = [
        {
            "source_id": source,
            "target_id": target,
            "nature": nature,
            "view_id": view_id,
        }
        for source, target, nature, view_id
        in sorted(edges)
    ]

    return (
        root.attrib["Version"],
        root.attrib["Date"],
        hashlib.sha256(raw).hexdigest(),
        weaknesses,
        relations,
        skipped,
    )


def check_nvd_file(path, meta_path):
    meta = {}

    for line in meta_path.read_text(
        encoding="utf-8-sig"
    ).splitlines():

        key, separator, value = line.partition(":")

        if separator:
            meta[key.strip().lower()] = value.strip()

    digest = hashlib.sha256()
    size = 0

    with gzip.open(path, "rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)

    sha = digest.hexdigest()

    if (
        size != int(meta["size"])
        or sha != meta["sha256"].lower()
    ):
        raise ValueError(
            "NVD: файл не соответствует META; "
            "скачайте заново"
        )

    return sha, meta["lastmodifieddate"]


def normalize_cve(cve, year):
    cve_id = cve["id"]

    if not re.fullmatch(
        rf"CVE-{year}-[0-9]{{4,}}",
        cve_id,
    ):
        raise ValueError(
            "CVE не соответствует году выгрузки"
        )

    status = cve.get("vulnStatus") or "Unknown"

    if status.lower() == "rejected":
        return None, []

    metrics = cve.get("metrics", {}).get(
        "cvssMetricV31",
        [],
    )

    usable = [
        metric
        for metric in metrics
        if (
            metric.get("cvssData", {}).get("version")
            == "3.1"
            and metric.get("cvssData", {}).get(
                "baseScore"
            ) is not None
        )
    ]

    usable.sort(
        key=lambda metric: (
            metric.get("source") != "nvd@nist.gov",
            metric.get("type") != "Primary",
            metric.get("source", ""),
            float(metric["cvssData"]["baseScore"]),
        )
    )

    chosen = usable[0] if usable else None

    score = (
        float(chosen["cvssData"]["baseScore"])
        if chosen
        else None
    )

    if score is not None and not 0 <= score <= 10:
        raise ValueError("Недопустимый CVSS")

    row = {
        "id": cve_id,
        "feed_year": year,
        "published": as_utc(cve["published"]),
        "modified": as_utc(cve["lastModified"]),
        "status": status,
        "cvss31": score,
        "cvss31_source": (
            chosen.get("source")
            if chosen
            else None
        ),
    }

    ids = set()

    for weakness in cve.get("weaknesses", []):
        for item in weakness.get("description", []):
            match = re.fullmatch(
                r"CWE-([1-9][0-9]*)",
                item["value"],
            )

            if match:
                ids.add(int(match.group(1)))

    mappings = [
        {
            "cve_id": cve_id,
            "cwe_id": cwe_id,
        }
        for cwe_id in sorted(ids)
    ]

    return row, mappings


def register_source(db, source):
    db.execute(
        pg_insert(DataSource)
        .values(**source)
        .on_conflict_do_nothing(
            index_elements=["code"]
        )
    )


def unchanged(db, code, sha):
    previous = db.scalar(
        select(ImportRun.sha256)
        .where(
            ImportRun.source_code == code
        )
        .order_by(ImportRun.id.desc())
        .limit(1)
    )

    return previous == sha


def record_import(
    db,
    code,
    version,
    source_date,
    sha,
    counts,
):
    db.add(
        ImportRun(
            source_code=code,
            version=version,
            source_date=source_date,
            sha256=sha,
            counts=counts,
        )
    )

    return counts


def import_cwe(db, directory):
    (
        version,
        date,
        sha,
        nodes,
        edges,
        skipped,
    ) = read_cwe(
        directory / "cwe.xml.zip"
    )

    register_source(db, CWE_SOURCE)

    if unchanged(db, "cwe", sha):
        return None

    db.execute(delete(CweRelation))
    db.execute(delete(CweWeakness))

    db.execute(
        insert(CweWeakness),
        nodes,
    )

    db.execute(
        insert(CweRelation),
        edges,
    )

    return record_import(
        db,
        "cwe",
        version,
        date,
        sha,
        {
            "weaknesses": len(nodes),
            "relations": len(edges),
            "skipped_relations": skipped,
        },
    )


def import_nvd(db, directory, year):
    import ijson

    name = f"nvdcve-2.0-{year}"

    path = directory / f"{name}.json.gz"

    sha, date = check_nvd_file(
        path,
        directory / f"{name}.meta",
    )

    code = f"nvd-{year}"

    register_source(
        db,
        {
            "code": code,
            "publisher": (
                "NIST National Vulnerability Database"
            ),
            "url": f"{NVD_BASE}/{name}.json.gz",
            "license_url": (
                "https://www.nist.gov/open/license"
            ),
        },
    )

    if unchanged(db, code, sha):
        return None

    header = {}

    with gzip.open(path, "rb") as stream:
        for prefix, event, value in ijson.parse(stream):
            if (
                prefix in {"version", "totalResults"}
                and event in {
                    "string", "number", "integer"
                }
            ):
                header[prefix] = value

                if len(header) == 2:
                    break

    if (
        header.get("version") != "2.0"
        or int(header.get("totalResults", 0)) <= 0
    ):
        raise ValueError(
            "Неожиданный формат или пустая выгрузка NVD"
        )

    db.execute(
        delete(CveRecord)
        .where(CveRecord.feed_year == year)
    )

    records = []
    links = []

    count = 0
    rejected = 0
    linked = 0
    total = 0

    def flush_batch():
        if records:
            db.execute(
                insert(CveRecord),
                records,
            )

        if links:
            db.execute(
                insert(CveWeakness),
                links,
            )

        records.clear()
        links.clear()

    with gzip.open(path, "rb") as stream:
        for item in ijson.items(
            stream,
            "vulnerabilities.item",
        ):
            total += 1

            row, mappings = normalize_cve(
                item["cve"],
                year,
            )

            if row is None:
                rejected += 1
                continue

            records.append(row)
            links.extend(mappings)

            count += 1
            linked += len(mappings)

            if len(records) >= 500:
                flush_batch()

        flush_batch()

    if (
        total != int(header["totalResults"])
        or not count
    ):
        raise ValueError(
            "NVD: число записей не соответствует заголовку"
        )

    return record_import(
        db,
        code,
        "2.0",
        date,
        sha,
        {
            "records": count,
            "mappings": linked,
            "rejected": rejected,
        },
    )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "dataset",
        choices=[
            "cwe",
            "nvd-2025",
            "nvd-2026",
        ],
    )

    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("/data"),
    )

    args = parser.parse_args()

    with SessionLocal.begin() as db:
        db.execute(
            text(
                "SELECT pg_advisory_xact_lock(8642026)"
            )
        )

        if args.dataset == "cwe":
            counts = import_cwe(
                db,
                args.dir,
            )
        else:
            counts = import_nvd(
                db,
                args.dir,
                int(args.dataset[-4:]),
            )

    result = (
        counts
        if counts is not None
        else "данные не изменились"
    )

    print(f"{args.dataset}: {result}")


if __name__ == "__main__":
    main()