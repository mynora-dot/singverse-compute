#!/usr/bin/env python3
"""Make bounded, versioned MDX spectral tiles from a calibration-only manifest."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from singverse_compute.infrastructure.uvr_audio import (
    BINS,
    CHUNK,
    FRAMES,
    HOP,
    NFFT,
    spectrum,
)

SAMPLE_RATE = 44_100
SAMPLE_FRACTIONS = (0.15, 0.4, 0.7)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=False)
    manifest_dir = args.manifest.resolve().parent
    tile_duration = CHUNK / SAMPLE_RATE
    records = []
    for entry in json.loads(args.manifest.read_text()):
        source = (manifest_dir / entry["path"]).resolve(strict=True)
        duration_output = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(source),
            ],
            text=True,
        )
        duration = float(duration_output)
        with source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()

        for fraction in SAMPLE_FRACTIONS:
            start = max(0, (duration - tile_duration) * fraction)
            raw = subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-ss",
                    str(start),
                    "-i",
                    str(source),
                    "-t",
                    str(tile_duration),
                    "-ac",
                    "2",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-f",
                    "f32le",
                    "-",
                ],
            )
            samples = np.frombuffer(raw, dtype="<f4").reshape(-1, 2).T
            tile = np.zeros((2, CHUNK), dtype="float32")
            sample_count = min(CHUNK, samples.shape[1])
            tile[:, :sample_count] = samples[:, :sample_count]

            target = args.output / f"{len(records):06}.npy"
            np.save(target, spectrum(tile), allow_pickle=False)
            records.append(
                {
                    "tile": target.name,
                    "sourceSha256": digest,
                    "start": start,
                    "nfft": NFFT,
                    "hop": HOP,
                    "frames": FRAMES,
                    "frequencyBins": BINS,
                }
            )
    output = args.output / "calibration.json"
    output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
    print(f"Prepared {len(records)} bounded tiles; keep validation songs separate.")


if __name__ == "__main__":
    main()
