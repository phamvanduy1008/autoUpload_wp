import asyncio
import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch

from auto_upload.content.batch_rate import BatchRate,BudgetExpired
from auto_upload.content.fact_guard import Evidence
from auto_upload.job_queue import WritingQueue,AUTO_WRITE
from auto_upload.ui.desktop_worker import Jobs,sidecar


class TwoPassTests(unittest.TestCase):
    def test_budget_combines_two_passes(self):
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        with patch("auto_upload.content.batch_rate.time.monotonic",return_value=100) as clock:
            rate.begin()
            clock.return_value=143
            spent=rate.spent()
            clock.return_value=999
            rate.begin(spent)
            self.assertEqual(rate.spent(),43)
            with self.assertRaises(BudgetExpired):rate.sleep(78)
            clock.return_value+=76
            with self.assertRaises(BudgetExpired):rate.wait()

    def test_deadline_cancels_request(self):
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        cancelled=[]
        async def slow(**kwargs):
            try:await asyncio.sleep(4)
            finally:cancelled.append(True)
        client=Mock()
        client.aio.models.generate_content=slow
        rate.begin(118.25)
        with self.assertRaises(TimeoutError):rate.request(client,"a",[],None,"fast",False)
        self.assertTrue(cancelled)

    def test_persisted_two_pass_order(self):
        with TemporaryDirectory() as folder, sqlite3.connect(":memory:") as db:
            queue=WritingQueue(db)
            rows=queue.enqueue("site",AUTO_WRITE,[dict(path=Path(folder)/f"{n}.json",
                sku=str(n),valid=False,source="abc") for n in range(3)])
            worker=Jobs(AUTO_WRITE,rows,"site","","model")
            worker.rate=BatchRate()
            self.addCleanup(worker.rate.close,None)
            worker.store=Mock()
            events=[]
            def write(row):
                sku=row["sku"]
                events.append("write"+sku)
                sidecar(row["path"]).write_text(json.dumps({"repair_body":sku!="1"}))
                return "Đã viết"
            def repair(row,*args):
                events.append("repair"+row["sku"])
                return "Đã sửa"
            with patch.object(worker,"process",side_effect=write),patch(
                    "auto_upload.ui.desktop_worker.repair_saved",side_effect=repair):
                worker.client=None
                worker.run_writing(queue)
            self.assertEqual(events,["write0","write1","write2","repair0","repair2"])
            self.assertFalse(list(queue.recoverable("site")))
            queue.defer(rows[0],{"repair_body":True},43)
            queue.transition(rows[0]["queue_id"],"repair_running")
            queue.reconcile("site",[dict(rows[0],valid=True,ok=False)])
            _,resumed,state=next(queue.recoverable("site"))
            self.assertEqual((state,resumed["spent"]),("repair_running",43))
            sidecar(rows[0]["path"]).write_text("{}")
            queue.reconcile("site",[dict(rows[0],valid=True,ok=False)])
            self.assertFalse(list(queue.recoverable("site")))

    def test_conflicting_source_and_lcd(self):
        self.assertIn("source",Evidence("size M - size L").inspect({}))
        self.assertTrue(Evidence("Size M").issues("Size L"))
        e=Evidence("Trừ màn hình LCD")
        self.assertTrue(e.issues("Dùng trên màn hình LCD"))
        self.assertFalse(e.issues("Không dùng trên màn hình LCD"))
