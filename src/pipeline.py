"""Command-line entry point shared by Compose, Codespaces and batch jobs."""
import argparse

from src.config import settings
from src.sources import demo, live
from src.storage import Bronze
from src.warehouse import initialized, publish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["bootstrap", "demo", "live", "replay"])
    parser.add_argument("snapshot", nargs="?")
    args = parser.parse_args()
    cfg = settings()
    if args.mode == "bootstrap":
        if cfg["dsn"] or initialized(cfg):
            print("Skipping local bootstrap for external or initialized database.")
            return
        args.mode = "demo"
    if args.mode == "replay":
        if not args.snapshot:
            parser.error("replay needs a snapshot ID")
        obj = Bronze(cfg["bronze"], args.snapshot)
    else:
        frames = demo(cfg["resolution"]) if args.mode == "demo" else live(cfg)
        obj = Bronze.create(cfg["bronze"], args.mode, cfg["resolution"], frames)
    publish(cfg, obj)


if __name__ == "__main__":
    main()
