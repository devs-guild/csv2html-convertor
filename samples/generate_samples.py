#!/usr/bin/env python3
"""Generate realistic Linux server inventory CSVs for testing csv2html.py."""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

HEADERS = [
    "hostname", "ip_address", "environment", "status", "os_family", "os_version",
    "kernel", "region", "datacenter", "role", "cpu_cores", "ram_gb",
    "disk_total", "disk_used_pct", "uptime_days", "owner_team", "patch_status",
    "last_patched", "ssh_port", "monitoring_agent", "backup_enabled",
    "cost_center", "asset_tag", "notes",
]

ENVS = ["prod", "staging", "dev", "dr"]
STATUSES = ["active", "active", "active", "active", "maintenance", "degraded", "decommissioned"]
OS_LIST = [
    ("RHEL", "9.4", "5.14.0-427.el9.x86_64"),
    ("RHEL", "8.10", "4.18.0-553.el8.x86_64"),
    ("Ubuntu", "24.04 LTS", "6.8.0-45-generic"),
    ("Ubuntu", "22.04 LTS", "5.15.0-119-generic"),
    ("Rocky", "9.4", "5.14.0-427.28.1.el9_4.x86_64"),
    ("Debian", "12", "6.1.0-25-amd64"),
]
REGIONS = [("us-east", "iad-dc1"), ("us-west", "sjc-dc2"), ("eu-central", "fra-dc1"), ("ap-south", "bom-dc1")]
ROLES = ["web", "api", "db", "cache", "worker", "k8s-node", "bastion", "monitor", "log"]
TEAMS = ["platform", "infra-ops", "payments", "data-eng", "security", "sre"]
PATCH_STATUSES = ["compliant", "compliant", "compliant", "pending_reboot", "outdated", "exempt"]
RAM_OPTS = [4, 8, 16, 32, 64, 128, 256, 512]
CPU_OPTS = [2, 4, 8, 16, 32, 64, 96]
DISK_OPTS = ["100G", "250G", "500G", "1T", "2T", "4T", "8T", "512M"]


def make_rows(count: int, seed: int = 42):
    rng = random.Random(seed)
    base_date = datetime(2026, 12, 19)
    rows = []
    for i in range(1, count + 1):
        env = rng.choice(ENVS)
        role = rng.choice(ROLES)
        region, dc = rng.choice(REGIONS)
        os_fam, os_ver, kernel = rng.choice(OS_LIST)
        hostname = f"{role}-{i:04d}.{env}.{region}.internal"
        ip = f"10.{rng.randint(0, 60)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        last_patch = (base_date - timedelta(days=rng.randint(0, 120))).strftime("%Y-%m-%d")
        notes = rng.choice([
            "",
            "Scheduled kernel update",
            "PCI-DSS scope host",
            "Requires change ticket before reboot",
            "NVMe tier storage",
            "",
            "",
        ])
        rows.append([
            hostname,
            ip,
            env,
            rng.choice(STATUSES),
            os_fam,
            os_ver,
            kernel,
            region,
            dc,
            role,
            str(rng.choice(CPU_OPTS)),
            str(rng.choice(RAM_OPTS)),
            rng.choice(DISK_OPTS),
            f"{rng.randint(8, 97)}%",
            str(rng.randint(0, 740)),
            rng.choice(TEAMS),
            rng.choice(PATCH_STATUSES),
            last_patch,
            "22" if env != "prod" else rng.choice(["22", "2222"]),
            rng.choice(["prometheus-node", "datadog-agent", "zabbix-agent2"]),
            rng.choice(["yes", "yes", "yes", "no"]),
            f"CC-{rng.randint(100, 999)}",
            f"SRV-{i:06d}",
            notes,
        ])
    return rows


def write_csv(path: Path, headers, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def main():
    out_dir = Path(__file__).parent
    write_csv(out_dir / "servers_sample.csv", HEADERS, make_rows(120, seed=42))
    print(f"Wrote {out_dir / 'servers_sample.csv'} (120 rows x {len(HEADERS)} cols)")

    # Write edge-case / XSS / formula-injection CSV
    edge_headers = ["hostname", "ip", "status", "delta", "notes", "status"]
    edge_rows = [
        ["web-01.prod", "10.0.2.10", "active", "-5", "Normal host, with \"quotes\"", "ok"],
        ["web-02.prod", "10.0.10.1", "alert", "+12.5%", "<script>alert('xss')</script></script>__HTML_TITLE__", "warn"],
        ["app-03.dev", "10.0.1.9", "active", "0", "=CMD|' /C calc'!A0", "ok"],
        ["db-04.prod", "192.168.1.5", "", "-1.25", "Line 1\nLine 2 with @SUM(1+1)", "critical"],
    ]
    write_csv(out_dir / "edge_cases.csv", edge_headers, edge_rows)
    print(f"Wrote {out_dir / 'edge_cases.csv'} ({len(edge_rows)} rows, duplicate headers, XSS & formula tests)")


if __name__ == "__main__":
    main()
