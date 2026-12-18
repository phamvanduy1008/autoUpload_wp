"""Ordered Gemini failover with cooldown shared within a single run."""
import os
import time
from threading import Lock

import httpx


def default_fallbacks():
    return os.getenv("GEMINI_FALLBACK_MODELS",os.getenv("GEMINI_FALLBACK_MODEL",""))


def model_order(primary, fallback):
    names=[primary,*(fallback or "").split(",")]
    return tuple(dict.fromkeys(s.strip().removeprefix("models/") for s in names if s.strip()))


def transient(exc):
    code=getattr(exc,"code",None)
    if code==429:
        info=(str(getattr(exc,"details",""))+" "+str(getattr(exc,"message",""))).lower()
        return "model" in info and "perprojectonly" not in info
    return code in (500,502,503,504) or isinstance(exc,(httpx.TimeoutException,TimeoutError))


class ModelPool:
    def __init__(self):
        self.until={}
        self.lock=Lock()

    def wait_seconds(self,primary,fallback):
        with self.lock:
            earliest=min(self.until.get(name,0) for name in model_order(primary,fallback))
        return max(0,earliest-time.monotonic())

    def run(self,primary,fallback,call,notify=None):
        order=model_order(primary,fallback)
        if not order:
            raise ValueError("Thiếu model Gemini")
        if len(order)==1:
            return call(order[0]),order[0]
        last=None
        for model in order:
            with self.lock:
                if self.until.get(model,0)>time.monotonic():
                    continue
            if model!=order[0]:
                if notify:notify("Dự phòng",model)
                else:print("Gemini fallback",model,flush=True)
            try:
                return call(model),model
            except Exception as exc:
                if not transient(exc):
                    raise
                last=exc
                code=getattr(exc,"code",None)
                seconds=300 if code==429 else 90
                with self.lock:
                    self.until[model]=time.monotonic()+seconds
                if notify:notify("Tạm nghỉ",f"{model} · {code or 'timeout'} · {seconds}s")
        if last is not None:
            raise last
        raise ValueError("Các model Gemini đang tạm nghỉ. Thử lại sau.")
