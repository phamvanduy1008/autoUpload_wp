import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from auto_upload.catalogue_jobs import Registry
from auto_upload.ui.product_links import ProductLinks, product_url


class LinkTests(unittest.TestCase):
    site="https://example.org"

    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_existing_registry_and_isolation(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"test.sqlite"
            reg=Registry(self.site,path)
            with reg.db:
                reg.db.execute("INSERT INTO remote VALUES (?,?,?,?,?)",(self.site,"A",1,"publish",""))
            self.assertEqual(reg.product_links(),[("A",1,"publish",None,None)])
            reg.remember(dict(sku="A",id=1,status="publish",name="Box",permalink=self.site+"/box/"))
            reg.close()
            other=Registry("https://other.org",path)
            self.assertEqual(other.product_links(),[])
            other.close()
            reg=Registry(self.site,path)
            self.assertEqual(reg.product_links(),[("A",1,"publish","Box",self.site+"/box/")])
            reg.remember(dict(sku="A",id=1,status="draft"))
            self.assertEqual(reg.product_links(),[("A",1,"draft","Box","")])
            reg.remember(dict(sku="A",id=1,status="trash"))
            self.assertFalse(reg.product_links())
            reg.close()

    def test_routes(self):
        canonical=self.site+"/san-pham/box/"
        fallback=self.site+"/?post_type=product&p=14"
        self.assertEqual(product_url(self.site,14,"publish",canonical),canonical)
        for link in (None,"https://other.org/box","file:///bad","javascript:alert(1)",canonical+"?preview=true"):
            self.assertEqual(product_url(self.site,14,"publish",link),fallback)
        for state in ("draft","future"):
            self.assertEqual(product_url(self.site,14,state,canonical),fallback+"&preview=true")

    def test_default_without_latest(self):
        store=Registry(self.site,":memory:")
        self.addCleanup(store.close)
        for i,state in enumerate(("publish","draft","draft","draft"),1):
            store.remember(dict(id=i,sku=str(i),status=state))
        dlg=ProductLinks(store,{},set())
        self.addCleanup(dlg.close)
        self.assertEqual(dlg.tabs.currentIndex(),0)
        self.assertEqual(len(dlg.rows),4)
        self.assertEqual([dlg.tabs.tabText(i) for i in range(dlg.tabs.count())],
                         ["Tất cả (4)","Đã đăng (1)","Bản nháp (3)","Đã hẹn (0)"])
        dlg.tabs.setCurrentIndex(2)
        self.assertEqual(len(dlg.rows),3)
        dlg.tabs.setCurrentIndex(3)
        self.assertFalse(dlg.copy_all.isEnabled())

    def test_latest_and_filters(self):
        store=Registry(self.site,":memory:")
        self.addCleanup(store.close)
        for i,state in enumerate(("publish","draft","future"),1):
            store.remember(dict(id=i,sku=str(i),status=state,name=f"Box {i}",
                                date_gmt="2030-01-01T00:00:00",permalink=self.site+f"/box-{i}/"))
        dlg=ProductLinks(store,{},{"2","3"})
        self.addCleanup(dlg.close)
        tabs=dlg.tabs
        def labels():
            return [tabs.tabText(i) for i in range(tabs.count())]
        self.assertEqual(tabs.currentIndex(),0)
        self.assertEqual(len(dlg.rows),3)
        self.assertEqual(labels(),["Tất cả (3)","Đã đăng (1)","Bản nháp (1)","Đã hẹn (1)","Vừa lưu (2)"])
        tabs.setCurrentIndex(2)
        self.assertEqual(dlg.rows[0][0],"2")
        dlg.search.setText("Box 3")
        self.assertEqual(labels(),["Tất cả (1)","Đã đăng (0)","Bản nháp (0)","Đã hẹn (1)","Vừa lưu (1)"])
        self.assertFalse(dlg.rows)
        tabs.setCurrentIndex(3)
        self.assertEqual(dlg.rows[0][0],"3")
        dlg.search.clear()
        tabs.setCurrentIndex(4)
        self.assertEqual(len(dlg.rows),2)
        self.assertEqual(dlg.actions[-1].text(),"Xem trước")
        tabs.setCurrentIndex(1)
        self.assertEqual(len(dlg.rows),1)
        self.assertEqual(dlg.actions[-1].text(),"Mở bài")
        with patch.object(dlg,"open_link") as visit:
            dlg.table.cellClicked.emit(0,3)
            visit.assert_called_once_with(self.site+"/box-1/")
            dlg.edit()
            visit.assert_called_with(self.site+"/wp-admin/post.php?post=1&action=edit")
        with patch("auto_upload.ui.product_links.QApplication") as qt:
            dlg.copy_list()
            qt.clipboard.return_value.setText.assert_called_once_with(self.site+"/box-1/")
        dlg.search.setText("not found")
        self.assertFalse(dlg.copy_all.isEnabled())
        self.assertFalse(dlg.actions[-1].isEnabled())
        dlg.search.clear()
        self.assertTrue(dlg.copy_all.isEnabled())
