"""Provision at build time, then strictly verify all NLP comparison resources.

No Django settings/database or application secrets are required. Normal runs
only verify installed resources. --download is explicit and intended for builds.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download', action='store_true', help='Install Stanza and pinned MiniLM resources into the application image.')
    parser.add_argument('--directory', help='Stanza directory; defaults to STANZA_RESOURCES_DIR or .nlp/stanza for a build.')
    args = parser.parse_args()
    from api import minilm
    from api.recommendation_nlp import COMPARISON_MODEL_OPTIONS, model_status

    if args.directory:
        os.environ['STANZA_RESOURCES_DIR'] = str(Path(args.directory).expanduser().resolve())
    if args.download:
        import stanza
        from huggingface_hub import snapshot_download

        target = os.environ.get('STANZA_RESOURCES_DIR') or str(ROOT / '.nlp' / 'stanza')
        os.environ['STANZA_RESOURCES_DIR'] = target
        stanza.download('en', model_dir=target, processors='tokenize,lemma', verbose=False)
        snapshot_download(minilm.REPOSITORY, revision=minilm.REVISION, local_dir=minilm.RESOURCE_DIR,
                          allow_patterns=minilm.RESOURCE_FILES)

    failed = False
    for model_id in COMPARISON_MODEL_OPTIONS:
        started = time.perf_counter()
        result = model_status(model_id, verify=True)
        failed |= not result['verified']
        print(json.dumps({'model': model_id, **result, 'cold_probe_seconds': round(time.perf_counter() - started, 3)}), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
