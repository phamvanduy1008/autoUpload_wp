import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from auto_upload import channels, automation, catalogue_jobs
from auto_upload.content.contact_footer import append_contact_footer


class ChannelTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,channels,"active",channels.active)
        self.root=Path(tmp.name)
        self.mem={}
        self.vault=Mock()
        self.vault.get_password.side_effect=lambda s,k:self.mem.get(k)
        self.vault.set_password.side_effect=lambda s,k,v:self.mem.update({k:v})
        self.vault.delete_password.side_effect=lambda s,k:self.mem.pop(k)
        self.enterContext(patch.object(automation,"vault",self.vault))
        self.enterContext(patch.object(catalogue_jobs,"HOME",self.root))
        self.enterContext(patch.dict(os.environ,GEMINI_API_KEY="original-token",CATALOGUE_WP_PASSWORD="original-pass"))
        self.c=channels.Channels(self.root)
        self.fields=dict(name="Demo",url="https://one.example/",user="test",mode="woo",model="test-model",fallback="")
        self.values={k:"private-"+k for k in channels.KEYS}

    def save(self,key="",values=None):
        return self.c.save(key,self.fields,self.values if values is None else values,self.vault,automation.SERVICE)

    def test_switch_and_restore(self):
        first=self.save()
        self.fields.update(url="https://two.example",mode="wp")
        second=self.save(values={"CATALOGUE_WP_PASSWORD":"test-other"})
        self.assertNotIn("private-",self.c.path.read_text("utf8"))
        self.assertNotIn("test-other",self.c.path.read_text("utf8"))
        self.assertEqual(channels.Channels(self.root).current,second["id"])
        with self.assertRaises(ValueError):automation.secret("gemini","GEMINI_API_KEY")
        self.assertEqual(append_contact_footer("text"),"text")
        pub=catalogue_jobs.publisher(second["url"],second["user"])
        self.assertFalse(pub.woo)
        self.assertEqual(pub.wp_auth,("test","test-other"))
        pub.close()
        with self.assertRaises(ValueError):catalogue_jobs.publisher(first["url"],first["user"])
        self.c.use(first["id"])
        pub=catalogue_jobs.publisher(first["url"],first["user"])
        self.assertEqual(pub.wc_auth,("private-CATALOGUE_WOO_KEY","private-CATALOGUE_WOO_SECRET"))
        pub.close()
        self.c.use("")
        self.assertEqual(automation.secret("gemini","GEMINI_API_KEY"),"original-token")

    def test_update_and_rollback(self):
        p=self.save()
        self.fields.update(model="another-model")
        self.save(p["id"],{})
        self.assertEqual(channels.active["model"],"another-model")
        with patch("auto_upload.channels.write_record",side_effect=OSError()):
            with self.assertRaises(OSError):self.save(p["id"],{"GEMINI_API_KEY":"replacement"})
        self.assertEqual(automation.secret("gemini","GEMINI_API_KEY"),"private-GEMINI_API_KEY")
        self.fields.update(user="another-account")
        with self.assertRaises(ValueError):self.save(p["id"],{})
        self.fields.update(url="https://other.example")
        with self.assertRaises(ValueError):self.save(p["id"])
        self.fields.update(url="http://other.example")
        with self.assertRaises(ValueError):self.save()
