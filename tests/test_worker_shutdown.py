"""Start the real worker in a child with a stub Telegram session."""
import asyncio
import os
from pathlib import Path
import signal
import subprocess
import sys
from types import SimpleNamespace


class StubTelegram:
    def on(self, event):
        return lambda handler: handler

    async def connect(self):
        pass

    async def is_user_authorized(self):
        return True

    async def get_me(self):
        return SimpleNamespace(id=42)

    async def catch_up(self):
        # Schedule after the worker has persisted its cursor and entered the loop.
        asyncio.get_running_loop().call_soon(os.kill, os.getpid(), signal.SIGTERM)

    async def disconnect(self):
        await asyncio.sleep(0)
        print('disconnected', flush=True)


def test_worker_terminates_gracefully_and_can_restart(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {'PATH': os.environ['PATH'], 'PYTHONPATH': str(root), 'FP_DATA_DIR': str(tmp_path),
           'FP_SERVICE_TOKEN': 'synthetic-' * 4, 'FP_PAGE_DELAY': '120'}
    for _ in range(2):
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), 'worker'],
                                cwd=root, env=env, capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines().count('disconnected') == 1


if __name__ == '__main__':
    from family_photo import cli, telegram
    telegram.telegram_client = lambda config: StubTelegram()
    cli.main()
