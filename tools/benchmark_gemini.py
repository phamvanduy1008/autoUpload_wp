"""Single-SKU benchmark. No publishing calls or cache reuse."""
from auto_upload.automation import (ENV_FILE, Rate, audit, digest, genai, load_dotenv, prepare,
                                    records, secret, types, write_record)
from pathlib import Path
import sys
from auto_upload.content.optimized_writer import write_article
import time
from auto_upload.ui.article_preview import render_preview,STYLE
from tools.comparison import compare


def benchmark(index,sku):
    path,product = next(records(index,[sku]))
    root = path.parent.parent/"benchmarks"/path.parent.name/(path.stem+"_benchmark")
    root.mkdir(parents=True,exist_ok=True)
    rate = Rate(10)
    options = types.HttpOptions(timeout=300000,retry_options=types.HttpRetryOptions(attempts=1))
    with genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=options) as client:
        for model,mode in [("gemini-4-hydrogen","compact"),("gemini-4-hydrogen","staged"),
                           ("gemini-3.5-flash-lite","staged")]:
            prefix = model+"_"+mode
            log = []
            metrics = dict(model=model,mode=mode,calls=log)
            key,contents,_ = prepare(path,product,model,{},True)
            start = time.monotonic()
            try:
                data = write_article(client,rate,model,digest([key,mode]),contents,"optimized-1",product,mode,log)
                metrics["seconds"] = round(time.monotonic()-start,2)
                data["source"] = digest(product)
                report = audit(product,data["content"])
                metrics.update(usage=data["usage"],audit=report)
                data["seo_preflight"] = report
                write_record(root/(prefix+".json"),data)
                article,panel = render_preview(path,data)
                (root/(prefix+".html")).write_text('<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+prefix+'</title><style>'+STYLE+'</style><main><article>'+article+'</article><aside>'+panel+'</aside></main></html>',"utf8")
            except Exception as exc:
                metrics["error"] = str(getattr(exc,"code",None) or type(exc).__name__)
                if isinstance(exc,ValueError):
                    print(str(exc)[:300])
            finally:
                metrics.setdefault("seconds",round(time.monotonic()-start,2))
                write_record(root/(prefix+"_metrics.json"),metrics)
                compare(root)
                print(metrics,flush=True)


if __name__=="__main__":
    load_dotenv(ENV_FILE,interpolate=False)
    benchmark(Path(sys.argv[1]),sys.argv[2])
