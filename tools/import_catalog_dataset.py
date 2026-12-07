"""Import a ZIP of the pinned GitHub exercise catalog without overwriting existing rows."""

import argparse
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from PIL import Image

from convert_catalog_gifs import convert_pending


REVISION = '7455efae41b330c265e7cd4b78dfa848e7ce5ebd'
CATALOG = Path(__file__).resolve().parents[1] / 'assets' / 'catalog'


def item_type(exercise):
    name = exercise['name'].lower()
    if 'stretch' in name:
        return 'stretch'
    if exercise['body_part'] == 'cardio':
        return 'cardio'
    if any(term in name for term in ('warm-up', 'warm up', 'arm circles', 'ankle circles')):
        return 'warmup'
    return 'strength'


def restore_media(path, archive, member):
    if path.is_file():
        try:
            with Image.open(path) as image:
                image.verify()
            return
        except (OSError, SyntaxError):
            pass
    data = archive.read(member)
    with Image.open(BytesIO(data)) as image:
        image.verify()
    path.write_bytes(data)


def import_catalog(zip_path):
    with ZipFile(zip_path) as archive:
        metadata = next(name for name in archive.namelist() if name.endswith('/data/exercises.json'))
        prefix = metadata.removesuffix('data/exercises.json')
        if prefix.rstrip('/') != f'exercises-dataset-{REVISION}':
            raise ValueError(f'Expected GitHub archive at {REVISION}')
        exercises = json.loads(archive.read(metadata))
        files = set(archive.namelist())
        missing = [exercise['id'] for exercise in exercises
                   if any(prefix + exercise[key] not in files for key in ('image', 'gif_url'))]
        if missing:
            raise ValueError(f'Media is missing from the source archive: {missing}')
        with closing(sqlite3.connect(CATALOG / 'exercises.db', timeout=120)) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            present = {row[0]: row[1:] for row in conn.execute(
                'SELECT source_id, thumbnail_path, gif_path FROM exercise_catalog')}
            added = 0
            for ex in exercises:
                source_id = ex['id']
                if source_id in present:
                    for relative, key in zip(present[source_id], ('image', 'gif_url')):
                        path = CATALOG.parents[1] / relative
                        restore_media(path, archive, prefix + ex[key])
                    continue
                thumb = f'thumbs/{source_id}{Path(ex["image"]).suffix.lower()}'
                gif = f'gifs/{source_id}.gif'
                for relative, key in ((thumb, 'image'), (gif, 'gif_url')):
                    path = CATALOG / relative
                    restore_media(path, archive, prefix + ex[key])
                conn.execute('''INSERT INTO exercise_catalog (
                    id, source_id, name_zh, name_en, item_type, body_part, equipment, target, muscle_group,
                    secondary_muscles_json, instructions_zh, instruction_steps_zh_json,
                    thumbnail_path, gif_path, attribution, source_commit, is_common
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)''', (
                    f'gymvisual-{source_id}', source_id, ex['name'], ex['name'], item_type(ex),
                    ex['body_part'], ex['equipment'], ex['target'], ex['muscle_group'],
                    json.dumps(ex['secondary_muscles'], ensure_ascii=False),
                    ex['instructions']['zh'], json.dumps(ex['instruction_steps']['zh'], ensure_ascii=False),
                    f'assets/catalog/{thumb}', f'assets/catalog/{gif}', ex['attribution'], REVISION,
                ))
                added += 1
            print(f'Imported {added} new exercises; source contains {len(exercises)} records', flush=True)
            convert_pending(conn)
            available = conn.execute('SELECT source_id, thumbnail_path, gif_path, animation_frames_json '
                                     'FROM exercise_catalog WHERE enabled = 1').fetchall()
            imported_ids = {row[0] for row in available}
            if any(ex['id'] not in imported_ids for ex in exercises):
                raise ValueError('Not all upstream exercises are enabled in the catalog')
            for source_id, thumbnail, gif, frames_json in available:
                frames = json.loads(frames_json)
                if not frames or any(not (CATALOG.parents[1] / path).is_file()
                                     for path in [thumbnail, gif, *frames]):
                    raise ValueError(f'Missing playable media for {source_id}')
                with Image.open(CATALOG.parents[1] / gif) as animation:
                    if animation.format != 'GIF' or animation.n_frames < 2:
                        raise ValueError(f'Invalid animation for {source_id}')
            print(f'Verified {len(available)} exercises with thumbnails, GIFs and playback frames', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip_path', type=Path)
    import_catalog(parser.parse_args().zip_path)
