import argparse
import json
import signal
import sys
from pathlib import Path

from .deployment import Deployment
from .github import configured_clients
from .importer import audit_history, import_history
from .inventory import InventoryError, freeze, mirror_entries, read_json, read_manifest, sha256
from .supplement import combine
from .supervisor import Checkpoint, Supervisor


def supervise(args):
    config = read_json(args.config)
    if not isinstance(config, dict):
        raise InventoryError(f"{args.config}: expected an object with GitHub configuration")
    if args.timeout <= 0:
        raise InventoryError("--timeout must be positive")
    entries = read_manifest(args.manifest)
    clients = configured_clients(config)
    with args.manifest.open("rb") as stream:
        context = {"manifest_sha256": sha256(stream), "github": config}
    audit_history(args.output, args.cache, entries)
    gateway = Deployment(args.output, config, *clients)
    gateway.preflight(entries)
    checkpoint = Checkpoint(args.state)
    releases = [entry["date"] for entry in entries]
    supervisor = Supervisor(checkpoint, gateway, context, releases, timeout=args.timeout)

    def interrupted(_signal, _frame):
        raise KeyboardInterrupt

    original = signal.signal(signal.SIGTERM, interrupted)
    try:
        try:
            supervisor.run(resume=args.command == "resume")
        except KeyboardInterrupt:
            checkpoint.stop()
            supervisor.run()
    finally:
        signal.signal(signal.SIGTERM, original)
    state = checkpoint.read()
    records = state["releases"]
    passed = sum(record.get("validation", {}).get("outcome") == "passed" for record in records.values())
    promoted = sum(bool(record.get("merge")) for record in records.values())
    print(f"Imported: {len(entries)}; validation passed: {passed}; merged: {promoted}")
    if blocker := next((release for release in releases if not records.get(release, {}).get("merge")), None):
        validation = records.get(blocker, {}).get("validation", {}).get("outcome", "not run")
        print(f"Earliest release blocking main: live.{blocker} ({validation})")
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description="Reconstruct LIVE555 release history")
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("inventory", help="freeze the pinned release inventory")
    inventory.add_argument("--mirror", type=Path, required=True)
    inventory.add_argument("--cache", type=Path, required=True)
    inventory.add_argument("--manifest", type=Path, required=True)
    inventory.add_argument("--supplements", type=Path, help="reviewed upstream gap fillers")
    for name, help_text in [
        ("import", "create or resume a source-only release repository"),
        ("audit", "verify that the complete archive inventory matches the Git history"),
    ]:
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--cache", type=Path, required=True)
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    for name, help_text in [
        ("status", "show the release supervisor checkpoint"),
        ("logs", "show supervisor events and links to Actions logs"),
        ("stop", "pause the release queue and prevent active promotion"),
    ]:
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--state", type=Path, default=Path("work/supervisor"))
    for name in ("run", "resume"):
        command = commands.add_parser(name, help=f"{name} GitHub validation and ordered promotion")
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--cache", type=Path, required=True)
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--state", type=Path, default=Path("work/supervisor"))
        command.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args()
    try:
        if args.command in {"run", "resume"}:
            return supervise(args)
        if args.command in {"status", "logs", "stop"}:
            checkpoint = Checkpoint(args.state)
            if args.command == "status":
                with checkpoint.lock("state"):
                    print(json.dumps(checkpoint.read(), indent=2))
            elif args.command == "logs":
                if not checkpoint.events.exists():
                    raise InventoryError(f"{checkpoint.events}: no supervisor logs yet")
                with checkpoint.events.open(encoding="utf-8") as events:
                    for line in events:
                        print(json.loads(line)["message"])
            else:
                checkpoint.stop()
        elif args.command == "inventory":
            entries = mirror_entries(args.mirror, args.cache)
            print(f"Pinned mirror: {len(entries)} releases", flush=True)
            if args.supplements is not None:
                baseline_count = len(entries)
                entries = combine(entries, args.cache, read_json(args.supplements))
                print(f"Accepted {len(entries) - baseline_count} supplemental releases", flush=True)
            freeze(args.manifest, entries)
            print(f"Recorded {len(entries)} releases in {args.manifest}")
        else:
            entries = read_manifest(args.manifest)
            if args.command == "import":
                import_history(args.output, args.cache, entries, lambda message: print(message, flush=True))
            else:
                count = audit_history(args.output, args.cache, entries)
                print(f"Verified {count} release commits and tags ({entries[0]['date']} to {entries[-1]['date']})")
                years = {int(entry["date"][:4]) for entry in entries}
                absent = sorted(set(range(min(years), max(years) + 1)) - years)
                if absent:
                    print("Years without verified releases: " + ", ".join(map(str, absent)))
    except (InventoryError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
