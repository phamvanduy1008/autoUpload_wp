"""Configure Gemini and WordPress, generate content, and preview or publish."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

from google import genai
from dotenv import load_dotenv
from auto_upload import HOME, ENV_FILE
from auto_upload.content.gemini_content import Rate, digest, prepare, result, retry, types, validate
from auto_upload.pdf.product_json import write_record
from auto_upload.publishing.wordpress_client import Publisher, valid_url
from auto_upload.content.seo_checks import audit, require_length, editorial_issues
from auto_upload.content.optimized_writer import optimized
from auto_upload.content.model_pool import default_fallbacks
from keyring.backends.Windows import WinVaultKeyring

SERVICE = "Catalogue Automation"
vault = WinVaultKeyring()


def secret(name, env):
    from auto_upload import channels
    if channels.active and channels.active.get("id") and env in channels.KEYS:
        value=vault.get_password(SERVICE,channels.credential_id(channels.active,env))
    else:
        value = os.environ.get(env) or vault.get_password(SERVICE,name)
    if not value:
        raise ValueError("Chưa cấu hình thông tin xác thực cho "+name)
    return value


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def records(index,skus,reader=read):
    index = index.resolve()
    data = read(index)
    selected = set(skus or [])
    seen = set()
    for row in data:
        if row.get("json_status")!="done" or (selected and row["sku"] not in selected):
            continue
        path = (index.parent/row["json_path"]).resolve()
        if not path.is_relative_to(index.parent):
            raise ValueError("Đường dẫn JSON nằm ngoài catalogue")
        product = reader(path)
        seen.add(product.get("Mã sản phẩm"))
        yield path,product
    if selected-seen:
        raise ValueError("SKU không tìm thấy: "+", ".join(sorted(selected-seen)))


def sidecar(path):
    return path.with_name(path.stem+"_ai.json")


FAST_VERSION = "fast-7-editor-2"


def writer_key(key, strategy="fast", fallback=None):
    version = FAST_VERSION if strategy == "fast" else "optimized-1"
    return digest([key, strategy, fallback, version])


def save(path,product,data):
    data["source"] = digest(product)
    data["seo_preflight"] = audit(product,data["content"])
    target = sidecar(path)
    if target.is_file():
        versions = path.parent/(path.stem+"_versions")
        try:
            old = read(target)
        except ValueError:
            damaged = target.read_bytes()
            versions.mkdir(exist_ok=True)
            (versions/(hashlib.sha256(damaged).hexdigest()+".invalid.json")).write_bytes(damaged)
        else:
            if old != data:
                write_record(versions/(digest(old)+".json"),old)
    write_record(target,data)
    from auto_upload.ui.article_preview import export
    export(path)


def generate_response(client,model,contents,config):
    if model.removeprefix("models/")!="gemini-4-hydrogen":
        return client.models.generate_content(model=model,contents=contents,config=config)
    from types import SimpleNamespace
    config = config.model_copy(update={"thinking_config":types.ThinkingConfig(thinking_level="LOW")})
    fragments = []
    usage = model_version = None
    for chunk in client.models.generate_content_stream(model=model,contents=contents,config=config):
        fragments.append(chunk.text or "")
        usage = chunk.usage_metadata or usage
        model_version = chunk.model_version or model_version
        if len(fragments)%40==0:
            print("Gemini stream",sum(map(len,fragments)),flush=True)
    return SimpleNamespace(text="".join(fragments),usage_metadata=usage,model_version=model_version)


def generate_article(client,rate,model,key,contents,config,version,product,fallback=None):
    history = []
    best = None
    request = contents
    for attempt in range(3):
        print(f"Gemini {model} - {attempt+1}/3",flush=True)
        try:
            def request_model(name):
                return retry(lambda:generate_response(client,name,request,config),rate)
            response,used = (rate.models.run(model,fallback,request_model)
                             if fallback else (request_model(model),model))
        except Exception as exc:
            if best is None:
                raise
            best["rewrite_error"] = type(exc).__name__
            break
        try:
            candidate = result(response,used,key,version,"direct",product)
            if used!=model:candidate["requested_model"]=model
        except ValueError as exc:
            issues = [str(exc)[:400]]
            history.append({"errors":issues})
        else:
            report = audit(product,candidate["content"])
            issues = [label for label,ok in report["checks"].items()
                      if ok is False and not label.startswith(("GTIN","SKU","Ảnh sản phẩm"))]
            if candidate["content"]["requires_review"]:
                issues.append(report["review"] or "Kiểm tra dữ liệu nguồn")
            history.append({"issues":issues,"words":report["main_words"],"usage":candidate["usage"]})
            rank = (not candidate["content"]["requires_review"],report["checks"]["Độ dài nội dung chính"],
                    -len(issues),-abs(report["main_words"]-1100))
            if best is None or rank>best_rank:
                best,best_rank = candidate,rank
            if not issues:
                break
        if attempt<2:
            feedback = ("Viết lại bản hoàn chỉnh theo schema. Sửa các lỗi sau: "+json.dumps(issues,ensure_ascii=False)
                        +". Giữ các phần đúng. Chỉ dùng dữ kiện gốc. Bản cũ để tham khảo: "
                        +(response.text or "")[:26000])
            request = [types.Content(role="user",parts=[*contents[0].parts,types.Part.from_text(text=feedback)])]
    if best is None:
        raise ValueError("Gemini chưa trả bài hợp lệ sau ba lượt")
    best["attempts"] = history
    best["usage"] = {k:sum(h.get("usage",{}).get(k,0) for h in history) for k in best["usage"]}
    return best


def run_ai(args):
    settings = read(args.prompts) if args.prompts else {}
    version = settings.get("version","1")
    rate = Rate(args.rpm)
    http_options = types.HttpOptions(timeout=300_000,retry_options=types.HttpRetryOptions(attempts=1))
    client = genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=http_options)
    try:
        if args.action=="models":
            for model in client.models.list():
                if "generateContent" in (model.supported_actions or []):
                    print(model.name,model.display_name,model.description or "")
            return
        if args.action=="batch-get":
            manifest = read(args.manifest)
            if not manifest.get("name"):
                raise ValueError("Batch chưa có ID. Kiểm tra danh sách job trước khi gửi lại.")
            remote = retry(lambda:client.batches.get(name=manifest["name"]),rate)
            state = remote.state.name
            print(state)
            if state!="JOB_STATE_SUCCEEDED":
                if state in {"JOB_STATE_FAILED","JOB_STATE_CANCELLED","JOB_STATE_EXPIRED"}:
                    raise ValueError("Batch kết thúc với trạng thái "+state)
                return
            entries = manifest["entries"]
            outputs = remote.dest.inlined_responses or []
            if len(entries)!=len(outputs):
                raise ValueError("Số kết quả Batch khác số yêu cầu")
            failures = 0
            for entry,output in zip(entries,outputs):
                path = Path(entry["path"])
                try:
                    if output.metadata and output.metadata.get("key")!=entry["key"]:
                        raise ValueError("Khóa kết quả Batch không khớp")
                    if output.error:
                        raise ValueError(f"Batch lỗi {output.error.code}")
                    product = read(path)
                    if digest(product)!=entry["source"]:
                        raise ValueError("Dữ liệu nguồn đã thay đổi từ lúc gửi Batch")
                    data = result(output.response,manifest["model"],entry["key"],manifest["version"],"batch",product)
                    require_length(data["content"])
                    write_record(HOME/"cache"/(entry["key"]+".json"),data)
                    save(path,product,data)
                except Exception as exc:
                    failures += 1
                    print(path.name, str(exc) if type(exc) is ValueError else type(exc).__name__,file=sys.stderr)
            if failures:
                raise ValueError(f"Batch lỗi {failures}/{len(entries)} sản phẩm")
            return
        from auto_upload.content.template_prompt import ensure,instructions
        def for_row(product):
            template=ensure(product,client,rate,args.model,args.fallback_model)
            if not template:return settings
            return dict(settings,default=settings.get("default","")+instructions(template))
        corpus = list(records(args.index,args.sku))
        if args.force and (not args.sku or len(corpus)!=1):
            raise ValueError("--force chỉ áp dụng cho đúng một sản phẩm")
        cache = HOME/"cache"
        busy = set()
        if args.action=="batch":
            if args.manifest.exists():
                raise ValueError("Đường dẫn manifest đã tồn tại. Dùng batch-get để tiếp tục.")
            requests,entries = [],[]
            for path,product in corpus:
                row_settings=for_row(product)
                key,contents,config = prepare(path,product,args.model,row_settings,args.image,args.row_evidence)
                if reuse(path,product,cache,key,args.force):
                    continue
                requests.append(types.InlinedRequest(contents=contents,config=config,metadata={"key":key}))
                entries.append(dict(path=str(path),key=key,source=digest(product)))
                if len(entries)==min(args.limit,100):
                    break
            if not entries:
                print("Đã có kết quả cho tất cả sản phẩm được chọn.")
                return
            estimated_size = sum(
                len(request.config.model_dump_json().encode()) +
                sum(len((part.text or "").encode()) + 2*len(part.inline_data.data or b"")
                    if part.inline_data else len((part.text or "").encode())
                    for content in request.contents for part in content.parts)
                for request in requests
            )
            if estimated_size>14_000_000:
                raise ValueError("Batch quá lớn. Giảm --limit hoặc tắt --image.")
            manifest = dict(model=args.model,version=version,entries=entries,display_name="catalogue-"+uuid.uuid4().hex)
            write_record(args.manifest,manifest)
            rate.wait()
            job = client.batches.create(model=args.model,src=requests,config={"display_name":manifest["display_name"]})
            manifest["name"] = job.name
            write_record(args.manifest,manifest)
            print(job.name)
            return
        tasks = []
        with ThreadPoolExecutor(max_workers=max(1,min(args.workers,8))) as pool:
            for path,product in corpus:
                row_settings=for_row(product)
                key,contents,config = prepare(path,product,args.model,row_settings,args.image,args.row_evidence)
                if args.strategy!="classic":
                    key = writer_key(key,args.strategy)
                if reuse(path,product,cache,key,args.force):
                    continue
                if key not in busy:
                    busy.add(key)
                    if args.strategy=="classic":
                        future = pool.submit(generate_article,client,rate,args.model,key,contents,config,version,product,args.fallback_model)
                    else:
                        future = pool.submit(optimized,client,rate,args.model,key,contents,version,
                                             product,args.strategy,row_settings,args.fallback_model)
                else:
                    future = next(task[-1] for task in tasks if task[2]==key)
                tasks.append((path,product,key,future))
                if len(tasks)>=args.limit:
                    break
            failures = 0
            for path,product,key,future in tasks:
                try:
                    data = dict(future.result())
                    if args.strategy=="fast" and editorial_issues(product,data):
                        data["source"]=digest(product)
                        data["seo_preflight"]=audit(product,data["content"])
                        write_record(HOME/"pending_editor"/(digest(str(path.resolve()))+".json"),data)
                        print(path,"Chờ bổ sung",data["seo_preflight"]["main_words"],"từ")
                        continue
                    require_length(data["content"])
                    write_record(cache/(key+".json"),data)
                    save(path,product,data)
                    print(path, data["usage"])
                except Exception as exc:
                    failures += 1
                    print(path,type(exc).__name__,getattr(exc,"code",""),file=sys.stderr)
            if failures:
                raise ValueError(f"Gemini lỗi {failures}/{len(tasks)} sản phẩm")
    finally:
        client.close()


def reuse(path,product,cache,key,force):
    if force:
        return False
    current = sidecar(path)
    for candidate in (current,cache/(key+".json")):
        if candidate.is_file():
            try:
                value = read(candidate)
                if not isinstance(value,dict) or value.get("key")!=key:
                    continue
                require_length(validate(json.dumps(value["content"])))
                if value.get("prompt_version")==FAST_VERSION and editorial_issues(product,value):
                    continue
            except (ValueError,KeyError,TypeError):
                continue
            save(path,product,value)
            return True
    return False


def run_wp(args):
    if args.sites:
        sites = read(args.sites)
        site = sites[args.site]
    else:
        site = {
            "url": os.environ.get("CATALOGUE_WP_URL",""),
            "user": os.environ.get("CATALOGUE_WP_USER",""),
            "mode": os.environ.get("CATALOGUE_WP_MODE","wp"),
        }
        if not site["url"] or not site["user"]:
            raise ValueError("Điền CATALOGUE_WP_URL và CATALOGUE_WP_USER trong .env")
        if site["mode"] not in ("wp","woo"):
            raise ValueError("CATALOGUE_WP_MODE phải là wp hoặc woo")
    url = valid_url(site["url"])
    site.setdefault("description_only_specs",url=="https://bia89khamthien.com")
    svc = "wp:"+url+":"+site["user"]
    password = secret(svc,"CATALOGUE_WP_PASSWORD") if args.apply or args.action=="check" else ""
    woo_secret = ""
    if password and site.get("mode")=="woo":
        site = {**site,"consumer_key":secret("woo-key:"+url,"CATALOGUE_WOO_KEY")}
        woo_secret = secret("woo-secret:"+url,"CATALOGUE_WOO_SECRET")
    HOME.mkdir(exist_ok=True)
    publisher = Publisher(site,password,woo_secret,HOME/"wordpress.sqlite")
    try:
        if args.action=="check":
            publisher.check()
            print("REST API kết nối thành công")
            return
        failures = 0
        seen = set()
        seen_content = set()
        for path,product in list(records(args.index,args.sku)):
            try:
                sku = product.get("Mã sản phẩm")
                if not sku or sku in seen:
                    print("Bỏ qua SKU trống hoặc đã chọn",sku)
                    continue
                seen.add(sku)
                ai = read(sidecar(path))
                if ai["source"]!=digest(product):
                    raise ValueError("Dữ liệu PDF đã thay đổi. Cần chạy Gemini lại.")
                if not args.apply:
                    print(json.dumps(audit(product,ai["content"]),ensure_ascii=False))
                fingerprint = digest(" ".join(ai["content"]["content_html"].casefold().split()))
                if fingerprint in seen_content:
                    raise ValueError("Nội dung trùng nguyên văn với SKU khác trong đợt này")
                saved = publisher.publish(path,product,ai["content"],args.status,args.date,
                                          args.update,preview=not args.apply,reviewed=args.reviewed)
                seen_content.add(fingerprint)
                print(json.dumps({"sku":sku,**(saved if not args.apply else
                      {k:saved.get(k) for k in ("id","link","permalink","status","yoast_check")})},ensure_ascii=False))
            except Exception as exc:
                failures += 1
                detail = str(exc) if type(exc) is ValueError else type(exc).__name__
                print(path, detail, file=sys.stderr)
        if failures:
            raise ValueError(f"WordPress lỗi {failures} sản phẩm")
    finally:
        publisher.close()


def main():
    load_dotenv(ENV_FILE,encoding="utf-8-sig",interpolate=False)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="service",required=True)
    key = commands.add_parser("key")
    key.add_argument("name",help="gemini hoặc tên trong hướng dẫn WordPress")
    ai = commands.add_parser("gemini")
    ai.add_argument("action",choices=["models","generate","batch","batch-get"])
    ai.add_argument("--index",type=Path)
    ai.add_argument("--sku",action="append")
    ai.add_argument("--model")
    ai.add_argument("--prompts",type=Path)
    ai.add_argument("--image",action=argparse.BooleanOptionalAction,default=True)
    ai.add_argument("--row-evidence",action="store_true")
    ai.add_argument("--force",action="store_true")
    ai.add_argument("--workers",type=int,default=1)
    ai.add_argument("--strategy",choices=["classic","compact","staged","fast"],default="compact")
    ai.add_argument("--fallback-model","--fallback-models",default=default_fallbacks())
    ai.add_argument("--rpm",type=int,default=10)
    ai.add_argument("--limit",type=int,default=20)
    ai.add_argument("--manifest",type=Path)
    cost = commands.add_parser("cost")
    for parameter,kind,default in [("products",int,2000),("input-tokens",int,1500),("output-tokens",int,1800),
                                   ("input-rate",float,None),("output-rate",float,None)]:
        cost.add_argument("--"+parameter,type=kind,default=default,required=default is None)
    wp = commands.add_parser("wordpress")
    wp.add_argument("action",choices=["check","publish"])
    wp.add_argument("--sites",type=Path)
    wp.add_argument("--site")
    wp.add_argument("--index",type=Path)
    wp.add_argument("--sku",action="append")
    wp.add_argument("--status",choices=["draft","future","publish"],default="draft")
    wp.add_argument("--date")
    wp.add_argument("--apply",action="store_true")
    wp.add_argument("--update",action="store_true")
    wp.add_argument("--reviewed",action="store_true")
    args = parser.parse_args()
    if args.service=="key":
        value = getpass.getpass("Thông tin xác thực: ")
        if not value:
            parser.error("Giá trị trống")
        vault.set_password(SERVICE,args.name,value)
    elif args.service=="cost":
        direct = args.products*(args.input_tokens*args.input_rate+args.output_tokens*args.output_rate)/1e6
        print(f"Direct USD {direct:.2f} | Batch USD {direct*.5:.2f}")
    elif args.service=="gemini":
        args.model = args.model or os.environ.get("GEMINI_MODEL")
        if args.action in ("generate","batch") and not (args.index and args.model and args.limit>0):
            parser.error("Cần --index, --model hoặc GEMINI_MODEL, và --limit dương")
        if args.action in ("batch","batch-get") and not args.manifest:
            parser.error("Cần --manifest")
        run_ai(args)
    else:
        if bool(args.sites)!=bool(args.site):
            parser.error("Dùng --sites cùng --site, hoặc điền website trong .env")
        if args.action=="publish" and not args.index:
            parser.error("Cần --index")
        run_wp(args)


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print(str(error) if type(error) is ValueError else type(error).__name__,file=sys.stderr)
        sys.exit(1)

