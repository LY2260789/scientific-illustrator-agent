import sys
from pathlib import Path
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from illustrator.com_client import IllustratorError
from illustrator.guarded_client import GuardedIllustratorClient


def stalled(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    time.sleep(10)


def disconnected(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    pipe.close()


def hung_window(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    pipe.send((None,'Illustrator is unresponsive. No drawing request was submitted.'))
    pipe.close()


class GuardTests(unittest.TestCase):
    def test_timeout_revokes_worker_and_rejects_follow_up(self):
        with GuardedIllustratorClient(timeout=5,worker=stalled) as client:
            client.timeout=.1
            with self.assertRaisesRegex(IllustratorError,'timed out during execute_jsx'):
                client.execute_jsx('sample')
            self.assertFalse(client.available)
            with self.assertRaisesRegex(IllustratorError,'stopped'):
                client.execute_jsx('next')

    def test_worker_disconnect_and_hung_window_stop_submission(self):
        for worker,reason in [(disconnected,'disconnected'),(hung_window,'unresponsive')]:
            with self.subTest(reason=reason),GuardedIllustratorClient(timeout=5,worker=worker) as client:
                with self.assertRaisesRegex(IllustratorError,reason):
                    client.create_document(100,100)
                self.assertFalse(client.available)
