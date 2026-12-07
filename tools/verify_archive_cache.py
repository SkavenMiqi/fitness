"""Offline regression and timing for archive pagination and unchanged refreshes."""
import os
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('KIVY_NO_ARGS', '1')
import main
from panels.archive import ArchivePanel, _PAGE_SIZE


def finish(panel):
    if panel._build_event is not None:
        panel._build_event.cancel()
        while panel._build_batch(0):
            pass


rows = [{'id': i, 'name_zh': f'Exercise {i}'} for i in range(333)]


def search(*, query, limit, offset, with_total=False, **filters):
    matches = [row for row in rows if query in row['name_zh']]
    assert limit == _PAGE_SIZE
    page = matches[offset:offset + limit]
    return (page, len(matches)) if with_total else page


with patch('panels.archive.db.search_catalog', side_effect=search) as search_catalog:
    started = perf_counter()
    panel = ArchivePanel(None)
    search_catalog.assert_not_called()
    panel._refresh()
    finish(panel)
    cold_ms = (perf_counter() - started) * 1000
    original = tuple(panel._grid.children)
    assert len(original) == 12 and panel._page_label.text == '1 / 28'
    panel._scroll.scroll_y = .42
    started = perf_counter()
    for _ in range(20):
        panel._refresh()
    warm_ms = (perf_counter() - started) * 1000 / 20
    assert tuple(panel._grid.children) == original
    assert panel._scroll.scroll_y == .42

    for page in range(1, 28):
        panel._next.dispatch('on_release')
        finish(panel)
        ids = [card._exercise['id'] for card in reversed(panel._grid.children)]
        assert ids == list(range(page * 12, min((page + 1) * 12, 333)))
    assert panel._next.disabled and not panel._prev.disabled
    panel._prev.dispatch('on_release')
    assert panel._page_label.text == '27 / 28'

    panel._search.text = 'Exercise 332'
    panel._refresh()
    finish(panel)
    assert panel._page_label.text == '1 / 1' and len(panel._grid.children) == 1
    panel._search.text = 'No match'
    panel._refresh()
    assert panel._page_label.text == '0 / 0' and panel._prev.disabled and panel._next.disabled

print(f'PASS first page of {len(rows)} exercises: {cold_ms:.1f} ms, unchanged refresh {warm_ms:.3f} ms')
print('PASS lazy load, 12 cards per page, navigation, search reset, and empty results')
