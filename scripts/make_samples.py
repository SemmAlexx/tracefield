"""Original synthetic inputs, never customer or identity-verification data."""

import csv
import json
import sqlite3
from pathlib import Path


def create(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "contacts.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "record_id",
                "team",
                "email",
                "phone",
                "pan_reference",
                "aadhaar_reference",
            ]
        )
        for i in range(1, 13):
            w.writerow(
                [
                    f"DEMO-{i:03}",
                    "North" if i % 2 else "South",
                    f"person{i}@example.test",
                    f"+1 202 555 {100 + i:04}",
                    "AAAAA1234A" if i in (2, 7) else "",
                    "9999 1111 2222" if i == 4 else "",
                ]
            )
    (folder / "vendors.jsonl").write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {
                    "vendor": "Original Paper Co",
                    "contact_email": "orders@example.test",
                    "phone": "",
                    "notes": "Synthetic catalogue contact",
                },
                {
                    "vendor": "Blue Loom Studio",
                    "contact_email": "hello@example.test",
                    "phone": "+1 202 555 0115",
                    "notes": "No identity verification performed",
                },
                {
                    "vendor": "Warehouse Demo",
                    "contact_email": "",
                    "phone": "",
                    "notes": "Order number 123456789012 is not a labelled identity finding",
                },
            ]
        )
        + "\n"
    )
    db = folder / "service.sqlite"
    if not db.exists():
        c = sqlite3.connect(db)
        c.execute(
            "CREATE TABLE service_contacts(id INTEGER PRIMARY KEY, department TEXT, email TEXT, mobile TEXT)"
        )
        c.executemany(
            "INSERT INTO service_contacts VALUES (?,?,?,?)",
            [
                (1, "Service", "service@example.test", "+1 202 555 0116"),
                (2, "Returns", "returns@example.test", ""),
                (3, "Warehouse", "", ""),
            ],
        )
        c.commit()
        c.close()
    return folder


if __name__ == "__main__":
    import sys

    create(Path(sys.argv[1] if len(sys.argv) > 1 else ".artifacts/synthetic-inputs"))
