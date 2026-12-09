"""Exercise automatic BP -> real bridge -> visible Fluent UI, using labelled test data."""
import asyncio
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFont, QImage
from unittest.mock import patch
from app.components.game_icon import GameIcon
from qasync import QEventLoop
from app.view.guide_interface import GuideInterface
from app.common.qfluentwidgets import setTheme, Theme, MessageBoxBase
from app.ai.guide import DATA, bundled_data

app = QApplication([])
app.setFont(QFont('Microsoft YaHei', 10))
loop = QEventLoop(app)
asyncio.set_event_loop(loop)
page = GuideInterface(auto_start=False)
page.resize(1120, 840)
page.show()


async def wait_analysis():
    for _ in range(100):
        if page.runtime.draft_task and page.runtime.draft_task.done():
            await page.runtime.draft_task
            break
        await asyncio.sleep(.03)
    assert page.draft_panel.result, page.draft_panel.status.text()


async def smoke():
    runtime = page.runtime
    runtime.tracker.from_gameflow({'phase': 'ChampSelect', 'gameData': {'queue': {'id': 420}}})
    session = {'localPlayerCellId': 4, 'myTeam': [
        {'cellId': 0, 'championId': 266, 'assignedPosition': 'top'},
        {'cellId': 4, 'championId': 0, 'assignedPosition': 'middle'}],
        'theirTeam': [{'championId': 99, 'assignedPosition': ''}],
        'actions': [[{'type': 'ban', 'completed': True, 'championId': 81}]]}
    runtime.set_draft_session(session)
    runtime.publish()
    fixture = str(DATA.parents[2] / 'integration/demo-dataset.json')
    runtime.set_statistics([fixture, fixture])
    await wait_analysis()
    assert 'SYNTHETIC' in page.draft_panel.status.text()
    assert page.draft_panel.body.isVisible()
    assert all(icon.isVisible() for team in page.draft_panel.team_icons for icon in team)
    assert page.draft_panel.team_icons[0][2].pixmap() is None
    assert page.draft_panel.team_icons[0][0].pixmap() is not None
    assert all('亚托克斯' not in row.title.text() for row in page.draft_panel.picks)
    assert page.draft_panel.picks[0].icon.pixmap() is not None
    assert '选入后' in page.draft_panel.picks[0].title.text()
    assert '位置胜率' in page.draft_panel.picks[0].detail.text()
    assert page.draft_panel.result['inferred']
    assert not {'99', '81', '266'}.intersection(s['championKey'] for s in page.draft_panel.result['suggestions'])
    page.draft_panel.role.setCurrentIndex(1)
    await wait_analysis()
    assert all(s['role'] == 0 for s in page.draft_panel.result['suggestions'])
    # Construct both dialog bodies, inspect their real widgets, and avoid a
    # nested modal event loop inside this async test. Native click was checked separately.
    inspected = []
    def inspect_dialog(dialog):
        icons = [icon for icon in dialog.findChildren(GameIcon) if icon.pixmap() is not None and not icon.pixmap().isNull()]
        assert len(icons) >= 3
        inspected.append(dialog)
        return 0
    with patch.object(MessageBoxBase, 'exec', inspect_dialog):
        page.show_candidate(page.draft_panel.result['suggestions'][0])
        page.load_mayhem_example()
        assert not page.hero_icon.pixmap().isNull()
        assert not page.equipment_card.rows[0][0].icon.pixmap().isNull()
        assert not page.extra_card.rows[0][0].icon.pixmap().isNull()
        page.show_details()
    assert len(inspected) == 2
    assert not page.opponent_card.isVisible()
    assert not page.phase_card.isVisible()
    assert page.mayhem_board.isVisible()
    for column in page.mayhem_board.columns.values():
        assert sum(row.isVisible() for row in column.rows) == 4
        column.toggle()
        assert sum(row.isVisible() for row in column.rows) == 10
        column.toggle()
    page.mark_augment_selected('jeweled_gauntlet')
    assert page.overrides['selected'] == ['jeweled_gauntlet']
    assert not page.result['augments']['offeredOnly']
    assert not page.offers_incomplete
    assert page.extra_card.heading.text() == '已选海克斯与配装'
    assert page.mayhem_board.undo_button.isVisible()
    page.undo_augment_selected()
    assert 'selected' not in page.overrides
    assert page.result['augments']['offeredOnly']
    page.on_mayhem_statistics({'champion': '63', 'data': {
        'patch': '.'.join(page.service.manifest['ddragonVersion'].split('.')[:2]), 'dataDate': 'SYNTHETIC-TEST', 'champion': {'id': 63},
        'pools': [{'stage': 3, 'rarity': 'prismatic', 'augments': [
            {'id': 1045, 'source': 'stage', 'pickRate': .1, 'sampleCount': 10000}]}]}})
    assert '登场' in page.extra_card.rows[0][2].text()
    assert '胜率' not in page.extra_card.rows[0][2].text()
    assert 'SYNTHETIC-TEST' in page.mayhem_board.note.text()
    assert page.mayhem_board.columns['prismatic'].rows[0].title.text().endswith('S · 热度')
    for theme in (Theme.DARK, Theme.LIGHT):
        setTheme(theme)
        app.processEvents()
        assert page.equipment_card.rows[0][0].icon.isVisible()
    # Decode every bundled image; verifies complete offline coverage, not URLs alone.
    count = 0
    data = bundled_data()
    for kind, records in (('champions', data['champions']), ('items', data['inventory']), ('augments', data['mayhem']['augments'])):
        for key, record in records.items():
            if not record.get('iconUrl'):
                continue
            path = DATA / 'images' / kind / (key + '.png')
            assert not QImage(str(path)).isNull(), str(path)
            count += 1
    assert count == 1276, count
    colored = QImage(str(DATA / 'images/augments/infernal_conduit.png'))
    assert colored.width() >= 128
    assert any(abs(colored.pixelColor(x, y).red() - colored.pixelColor(x, y).blue()) > 15
               and colored.pixelColor(x, y).alpha() > 100
               for x in range(0, colored.width(), 4) for y in range(0, colored.height(), 4))
    await runtime.close()
    page.close()
    print(f'Automatic DraftGap UI, role change, clickable hero advice, detail dialog, light/dark, {count} offline icons: passed')


with loop:
    loop.run_until_complete(smoke())
