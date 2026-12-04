"""Optional local-only handoff. Public Actions and Pages never get an outbox."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def private_outbox(public_data):
    configured = os.environ.get('KN_PRIVATE_RESEARCH_OUTBOX')
    local_app_data = os.environ.get('LOCALAPPDATA')
    if not configured or not local_app_data or os.environ.get('GITHUB_ACTIONS') or os.environ.get('CI'):
        return None
    location = Path(configured)
    if not location.is_absolute():
        return None
    try:
        roots = (Path(__file__).resolve().parents[1], Path.cwd().resolve(),
                 Path(public_data).resolve().parent.parent)
        private_root = (Path(local_app_data).resolve(strict=True) / 'KN-redakce')
        location = location.resolve(strict=True)
        if (location.is_dir() and location.is_relative_to(private_root)
                and not any(location.is_relative_to(root) for root in roots)
                and not any((parent / '.git').exists() for parent in (location, *location.parents))):
            return location
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def write_suggestion(outbox, item, suggestion):
    identity = str(item['id'])
    name = hashlib.sha256(identity.encode()).hexdigest() + '.json'
    target = outbox / name
    temporary = None
    try:
        if target.exists():
            return
        record = {'article_id': identity, 'source_url': item['url'], **suggestion}
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=outbox, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(record, handle, ensure_ascii=False)
            handle.write('\n')
        temporary.replace(target)
    except OSError:
        print('::warning::Interní návrh se nepodařilo uložit. Článek pokračuje bez štítku.')
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
