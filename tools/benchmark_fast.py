"""Generate a fresh local preview; never invokes a publishing endpoint."""
import time
from html import escape
from auto_upload.automation import (records, Path, Rate, genai, secret, prepare, digest, types, load_dotenv,
                        ENV_FILE, write_record, audit, sys)
from auto_upload.ui.article_preview import render_preview, STYLE
from auto_upload.content.optimized_writer import write_article, fast_article, RULES
from auto_upload.automation import FAST_VERSION, writer_key, read


def run(index,sku,model,saved=None):
    path,product = next(records(index,[sku]))
    root = path.parent.parent/"benchmarks"/path.parent.name/(path.stem+"_fast_"+time.strftime("%Y%m%d_%H%M%S"))
    root.mkdir(parents=True)
    print(root,flush=True)
    if saved:
        original = read(Path(saved))
        start = time.monotonic()
        data = fast_article(None,None,model,digest([product,original]),None,"fast-local",product,
                            [],RULES,0,saved=original)
        elapsed = round(time.monotonic()-start,4)
        data.update(mode="local-replay",saved_input=Path(saved).name)
        return export(path,product,root,data,elapsed,[])
    key,contents,_ = prepare(path,product,model,{},True)
    log = []
    options = types.HttpOptions(timeout=180000,retry_options=types.HttpRetryOptions(attempts=1))
    with genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=options) as client:
        start = time.monotonic()
        try:
            data = write_article(client,Rate(10),model,writer_key(key),
                                 contents,FAST_VERSION,product,"fast",log,repairs=2)
        except Exception as exc:
            print(type(exc).__name__,getattr(exc,"code",""),flush=True)
            if type(exc) is ValueError:
                print(str(exc)[:150])
            if getattr(exc,"code",None)==400:
                print(str(getattr(exc,"message",""))[:180])
            sys.exit(1)
        finally:
            elapsed = round(time.monotonic()-start,2)
            write_record(root/"calls.json",log)
            print(log,elapsed,flush=True)
    export(path,product,root,data,elapsed,log)


def export(path,product,root,data,elapsed,log):
    report = audit(product,data["content"])
    data.update(source=digest(product),seo_preflight=report,api_seconds=round(sum(e["seconds"] for e in log),2),
                elapsed=elapsed)
    write_record(root/"final.json",data)
    article,panel = render_preview(path,data)
    label = "Tự sửa bản gốc đã lưu · Không gọi API" if data["mode"]=="local-replay" else "Tạo mới"
    panel = panel.replace("<h2>",f'<p>{label}<br>{elapsed} giây · {data["usage"]["total"]:,} token</p><h2>',1)
    (root/"preview.html").write_text('<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+escape(data["model"])+' · Fast</title><style>'+STYLE+'</style><main><article>'+article+'</article><aside>'+panel+'</aside></main></html>',"utf8")
    print(data["attempts"],data["usage"],report)


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ENV_FILE,interpolate=False)
    run(Path(sys.argv[1]),sys.argv[2],sys.argv[3],*sys.argv[4:])
