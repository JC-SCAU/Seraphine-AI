"""Review page: automatic history, identity, preserved review, cards and privacy."""
import asyncio
from copy import deepcopy
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication, QPushButton
from qasync import QEventLoop
from app.ai.review import demo_game, markdown
from app.view.ai_interface import AiInterface

app = QApplication([])
loop = QEventLoop(app)
asyncio.set_event_loop(loop)
game = demo_game()
game['participantIdentities'] = [{'participantId': 1, 'player': {'puuid': 'private-test'}}]
summary = deepcopy(game)
summary['participants'] = summary['participants'][:1]
second = deepcopy(game)
second['gameId'] = 'SECOND-REVIEW'
second['gameDuration'] = 2400
second_summary = deepcopy(second)
second_summary['participants'] = second_summary['participants'][:1]


class Transport:
    async def lcu(self, path):
        if path == '/lol-summoner/v1/current-summoner': return {'puuid': 'private-test'}
        if '/matches?' in path: return {'games': {'games': [summary, second_summary]}}
        if '/games/SECOND-REVIEW' in path: return second
        if '/games/' in path: return game


page = AiInterface(transport=Transport())
page.resize(1100, 880)
page.show()


async def smoke():
    assert page.context is None
    assert not any('高级选人' in button.text() for button in page.findChildren(QPushButton))
    assert not hasattr(page, 'analyze_button')
    await page.review_latest()
    assert page.context and not page.demo, page.status.text()
    assert page.matches.count() == 2
    assert page.context['metrics']['kills'] == 4
    assert '4 / 9 / 12' in page.metrics['kda'].text.text()
    assert page.hero.pixmap() is not None
    assert page.context['goals']
    assert 'private-test' not in markdown(page.context)
    # Switching matches goes through the Qt signal; a mismatched asyncSlot
    # signature used to abort the process here.
    page.matches.setCurrentIndex(1)
    await asyncio.sleep(0.05)
    assert page.context['duration'] == 2400, page.status.text()
    assert page.export_button.isEnabled()
    assert page.matches.currentIndex() == 1
    previous = page.context
    page.on_phase('ChampSelect')
    assert page.context is previous
    page.on_phase('None')
    assert page.context is previous
    page.client_ended()
    assert page.context is previous
    page.load_demo()
    assert page.demo and '示例' in page.status.text()
    if len(sys.argv) > 1: page.grab().save(sys.argv[1])
    page.end_timer.stop()
    page.close()
    print('Review UI: automatic history, safe identity, contribution/goals, no draft controls, persistent report, demo: passed')


with loop:
    loop.run_until_complete(smoke())
