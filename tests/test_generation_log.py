import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtWidgets import QApplication
from auto_upload.content.optimized_writer import stream, FastDraft, overload_delay
from auto_upload.ui.generation_log import GenerationLog
from auto_upload.ui.desktop_worker import Jobs


class LogTests(unittest.TestCase):
    def test_retry_hint_and_stream_for_repairs(self):
        error=SimpleNamespace(response=SimpleNamespace(headers={"Retry-After":"45"}),
                              details=[{"retryDelay":"24.5s"}])
        self.assertEqual(overload_delay(error,0),45)
        client=Mock()
        client.models.generate_content_stream.return_value=[]
        log=[dict(model="test-flash-lite",error="503")]
        with patch.object(FastDraft,"model_validate_json",return_value="ok"):
            stream(client,"test-flash-lite",[],"",FastDraft,"patch",log,Mock())
        client.models.generate_content_stream.assert_called_once()
        client.models.generate_content.assert_not_called()

    def test_retry_and_success(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        panel=GenerationLog()
        panel.begin([{},{}],"test")
        panel.progress("123","Đang xử lý…")
        worker=Jobs("Viết AI",[],"","","test")
        worker.writing.connect(panel.append)
        client=Mock()
        error=RuntimeError("private response")
        error.code=503
        usage=SimpleNamespace(prompt_token_count=10,candidates_token_count=40,
                              thoughts_token_count=0,total_token_count=50)
        chunk=SimpleNamespace(text="{}",model_version="test",usage_metadata=usage)
        client.models.generate_content.side_effect=error
        client.models.generate_content_stream.return_value=[chunk]
        with patch("auto_upload.content.optimized_writer.time.sleep") as sleep, \
             patch.object(FastDraft,"model_validate_json",return_value="ok"):
            stream(client,"test-flash-lite",[],"",FastDraft,"fast",[],Mock(),
                   notify=lambda stage,msg:worker.writing.emit("123",stage,msg))
            self.assertIn(sleep.call_args.args[0],range(3,6))
            client.models.generate_content_stream.assert_called_once()
        # Same-thread signals are synchronous. Avoid pumping unrelated Qt windows.
        worker.writing.disconnect(panel.append)
        lines=[panel.table.item(i,3).text() for i in range(panel.table.rowCount())]
        self.assertTrue(any("50 token" in line for line in lines))
        self.assertTrue(any("503" in line and "2/2" in line for line in lines))
        self.assertNotIn("private response"," ".join(lines))
        panel.progress("123","Đã viết · 50 token")
        self.assertFalse(panel.timer.isActive())
        self.assertEqual(panel.table.item(0,2).text(),"Đã lưu")
        self.assertNotEqual(panel.table.item(0,4).text(),"—")
        panel.progress("234","Đang xử lý…")
        panel.progress("234","Lỗi · ServerError 503")
        panel.finish()
        self.assertEqual((panel.done,panel.errors,panel.pending),(1,1,0))
        panel.close()
        panel.deleteLater()
        worker.deleteLater()
        from PySide6.QtCore import QEvent
        app.sendPostedEvents(None,QEvent.DeferredDelete)
