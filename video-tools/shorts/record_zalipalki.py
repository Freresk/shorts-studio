"""Record one preset of the open-source zalipalki generator to a file via headless Chrome."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zalibrowser import ZalipalkiBrowser


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", required=True)
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--randomize", action="store_true")
    ap.add_argument("--profile", default="video-tools/shorts/out/zalibrowser/profile")
    ap.add_argument("--downloads", default="video-tools/shorts/out/zalibrowser/downloads")
    ap.add_argument("--screenshot", default=None, help="optional PNG of the preview canvas before recording")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with ZalipalkiBrowser(args.profile, args.downloads) as b:
        title = b.select_preset(args.preset, seed=args.seed, randomize=args.randomize)
        print("selected:", args.preset, "-", title, flush=True)
        if args.screenshot:
            import base64
            url = b.screenshot_dataurl()
            os.makedirs(os.path.dirname(args.screenshot), exist_ok=True)
            with open(args.screenshot, "wb") as f:
                f.write(base64.b64decode(url.split(",", 1)[1]))
            print("screenshot saved:", args.screenshot)
        time.sleep(0.3)
        print("starting recording", args.seconds, "s ->", out, flush=True)
        result = b.record(args.seconds, out)
        print("DONE", json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
