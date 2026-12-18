import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from auto_upload import catalogue_jobs as jobs
from auto_upload.content import fast_editor as editor, optimized_writer as ow
from auto_upload.content.seo_checks import audit, require_length, editorial_issues
from auto_upload.content.batch_rate import BudgetExpired
from auto_upload.job_queue import auto_write_rows


class FastEditorTests(unittest.TestCase):
    def setUp(self):
        key="Túi đựng"
        self.product={"Tên sản phẩm":key,"Ảnh":"a.png","Mã sản phẩm":"ABC"}
        meta=key+" này"+(" ví dụ"*7+".")*3
        self.body=ow.Complete(title=key,focus_keyword=key,seo_title=key+" cho căn bếp gia đình và nhà hàng Nhật Bản",
            introduction=key,short_description=meta,meta_description=meta,
            image_alt=key,image_caption=key,suggested_category="Gia dụng",review_reason="",
            keywords=[f"test{i}" for i in range(10)],
            sections=[dict(heading=key,paragraphs=[key+". "+"Ví dụ đơn giản. "*75]) for i in range(3)])
        self.extra=editor.Supplement(paragraphs=[
            editor.Addition(section=i,text=f"Ví dụ {i}. "+"Hãy so sánh kích thước trước khi chọn. "*7)
            for i in range(3)])

    def run_editor(self,*responses,client=None,repairs=0):
        with patch.object(ow,"stream",side_effect=[self.body,*responses]) as api:
            article=ow.fast_article(client,None,"test","key",[SimpleNamespace(parts=[])],"v",
                                    self.product,[],ow.RULES,repairs)
        return article,[call.args[5] for call in api.call_args_list]

    def test_deficit_only_verified_additions(self):
        result,stages=self.run_editor(self.extra,editor.Review(rejected=["1"]),editor.Review(rejected=[]),client=object())
        self.assertEqual(stages,["fast","supplement","verify","verify"])
        self.assertNotIn("Ví dụ 1.",result["content"]["content_html"])
        self.assertEqual(require_length(result["content"]),1024)
        self.assertFalse(editorial_issues(self.product,result))
        self.assertEqual(sum(v is True for v in audit(self.product,result["content"])["checks"].values()),15)

    def test_budget_does_not_destroy_partial(self):
        result,stages=self.run_editor(BudgetExpired())
        self.assertEqual(stages,["fast","supplement"])
        self.assertEqual(result["rewrite_error"],"BudgetExpired")
        self.assertIn("Độ dài nội dung chính",editorial_issues(self.product,result))

    def test_unverified_or_duplicate_additions(self):
        self.extra.paragraphs[1].text=self.extra.paragraphs[0].text
        self.extra.paragraphs[2].text+=" Túi nặng 555 kg."
        result,_=self.run_editor(self.extra,editor.Review(rejected=[]),BudgetExpired())
        self.assertEqual(audit(self.product,result["content"])["main_words"],965)
        self.assertNotIn("555",result["content"]["content_html"])

    def test_unconfirmed_claim_blocks_saving(self):
        result,_=self.run_editor(self.extra,editor.Review(rejected=[]),editor.Review(rejected=["0.0"]),client=object())
        self.assertIn("verify",editorial_issues(self.product,result))

    def test_previous_article_untouched_if_still_short(self):
        result,_=self.run_editor(BudgetExpired())
        with TemporaryDirectory() as tmp, patch.object(jobs,"HOME",Path(tmp)), \
             patch.object(jobs,"optimized",return_value=result),patch.object(jobs,"prepare",return_value=("abc",[],None)):
            path=Path(tmp)/"1.json"
            target=jobs.sidecar(path)
            target.write_text("old","utf8")
            message=jobs.generate(path,self.product,"test",None,None,True)
            self.assertTrue(message.startswith("Chờ bổ sung"))
            self.assertEqual(target.read_text("utf8"),"old")
            file,=(Path(tmp)/"pending_editor").glob("*.json")
            self.assertEqual(json.loads(file.read_text("utf8"))["seo_preflight"]["main_words"],906)

    def test_protects_existing_and_retries_legacy(self):
        row=dict(valid=True,words=49,sku="S",ok=False,error="",duplicate=False)
        rows=auto_write_rows([row,dict(row,protected=True),dict(row,remote="draft"),dict(row,words=1001)])
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]["retry_article"])

    def test_upper_limit(self):
        with self.assertRaises(ValueError):
            require_length({"content_html":"<h3>A</h3><h3>B</h3>"+"từ "*1201})

    def test_weight_disagreement(self):
        from auto_upload.content.fact_guard import Evidence
        evidence=Evidence("Yuzu 120g - Trọng lượng: 130g")
        self.assertTrue(evidence.issues("Yuzu 120g"))
        self.assertTrue(evidence.issues("Yuzu 130g"))
        self.assertFalse(evidence.issues("Yuzu"))

    def test_do_not_split_condition(self):
        phrase="Bạn có thể thử đặt chiếc túi trên bàn để xem chiều rộng, hãy so sánh với vật mẫu cần cất."
        self.assertIn(". Hãy",editor.shorten(phrase))
        self.assertEqual(editor.shorten("Nếu "+phrase),"Nếu "+phrase)
