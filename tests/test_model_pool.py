from unittest import TestCase
from unittest.mock import Mock,patch
from auto_upload.content.model_pool import ModelPool,model_order
from auto_upload.content.gemini_content import Rate
from auto_upload.content.optimized_writer import CallLog,FastDraft,stream

PRIMARY="gemini-3.5-flash-lite"
BACKUPS="gemini-3.8-flash,gemini-4-hydrogen,gemini-3.1-flash-lite"


def failure(code,details=""):
    err=RuntimeError()
    err.code=code
    err.details=details
    return err


class FallbackTests(TestCase):
    def test_order_cooldown_recovery(self):
        pool=ModelPool()
        call=Mock(side_effect=[failure(503),failure(504),failure(429,"per model"),"ok","ok","ok"])
        with patch("auto_upload.content.model_pool.time.monotonic",return_value=100) as clock:
            self.assertEqual(pool.run(PRIMARY,BACKUPS,call),("ok","gemini-3.1-flash-lite"))
            self.assertEqual([c.args[0] for c in call.call_args_list],[PRIMARY,*BACKUPS.split(",")])
            self.assertEqual(pool.run(PRIMARY,BACKUPS,call)[1],"gemini-3.1-flash-lite")
            clock.return_value=191
            self.assertEqual(pool.run(PRIMARY,BACKUPS,call)[1],PRIMARY)
        self.assertEqual(model_order(PRIMARY," models/"+PRIMARY+", other,other"),(PRIMARY,"other"))

    def test_no_switch_on_global_errors(self):
        for err in [failure(401),failure(403),failure(429,"project quota"),ValueError()]:
            call=Mock(side_effect=err)
            with self.assertRaises(type(err)):ModelPool().run(PRIMARY,BACKUPS,call)
            call.assert_called_once()

    def test_all_unavailable(self):
        pool=ModelPool()
        with self.assertRaises(RuntimeError):
            pool.run(PRIMARY,BACKUPS,Mock(side_effect=failure(503)))
        self.assertGreater(pool.wait_seconds(PRIMARY,BACKUPS),0)

    def test_switch_during_repair_only(self):
        rate=Rate(10)
        log=CallLog(BACKUPS,Mock())
        with patch("auto_upload.content.optimized_writer._request",side_effect=["draft",failure(503),"fix"]) as api:
            for stage in ["fast","patch"]:
                stream(None,PRIMARY,[],"",FastDraft,stage,log,rate)
        self.assertEqual(log.writer,PRIMARY)
        self.assertEqual([(c.args[1],c.args[5]) for c in api.call_args_list],
                         [(PRIMARY,"fast"),(PRIMARY,"patch"),("gemini-3.8-flash","patch")])
